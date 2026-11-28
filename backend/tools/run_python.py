"""Exécuteur Python sandbox pour le chat SINDIA.

Réutilise la whitelist d'`exploration.code_runner`, ajoute un garde-fou
anti-APIs dangereuses, timeout et limite de taille. Pas d'accès réseau /
FS / subprocess. Sortie = stdout (+ stderr si échec).
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import time
from typing import Any

from exploration.code_runner import _ALLOWED_IMPORTS_BASE, _check_imports
from core.identity import DEFAULT_USER_ID

_MAX_CHARS = int(os.getenv("PYTHON_EXEC_MAX_CHARS") or "8000")
_TIMEOUT = float(os.getenv("PYTHON_EXEC_TIMEOUT_S") or "5")

_FENCE_RE = re.compile(
    r"```(?:python|py)?\s*\n(.*?)```",
    re.IGNORECASE | re.DOTALL,
)
_INLINE_RE = re.compile(
    r"(?is)(?:exécute|execute|lance|run|évalue|evalue)\s+"
    r"(?:(?:ce|le|du|un)\s+)?(?:code\s+)?(?:python\s*)?[:：]?\s*(.+)$"
)
# « python generate_password.py » / « python3 ./main.py »
_SHELL_FILE_RE = re.compile(
    r"(?i)^\s*(?:python3?|py)\s+([^\s]+\.py)\s*$"
)

# Motifs refusés même si l'import est whitelisté
_DENY_RE = re.compile(
    r"(?i)(?:"
    r"\b__\w+__\b|"
    r"\bgetattr\s*\(|\bsetattr\s*\(|\bdelattr\s*\(|"
    r"\bglobals\s*\(|\blocals\s*\(|\bvars\s*\(|"
    r"\bopen\s*\(|\binput\s*\(|\bbreakpoint\s*\(|"
    r"\bcompile\s*\(|\bexec\s*\(|\beval\s*\(|"
    r"\b__import__\s*\(|"
    r"\bos\.|\bsys\.|\bsubprocess\.|\bpathlib\.|\bsocket\.|"
    r"\burllib\b|\brequests\b|\bhttp\.|\bpickle\.|\bctypes\.|"
    r"\bshutil\.|\bsignal\.|\bmultiprocessing\.|"
    r"\bpty\.|\bfcntl\.|\bresource\."
    r")"
)


def extract_python_code(text: str | None) -> str | None:
    """Extrait un bloc ```python ou le code après « exécute : … »."""
    raw = (text or "").strip()
    if not raw:
        return None
    m = _FENCE_RE.search(raw)
    if m:
        code = m.group(1).strip()
        return code or None
    m = _INLINE_RE.search(raw)
    if m:
        code = m.group(1).strip().strip("`")
        # Si le reste ressemble à du python (print / = / def / import)
        if re.search(r"(?i)\b(?:print|def|import|for|while|if|lambda)\b|=|\(", code):
            return code
    # Message = code pur (print / def en tête)
    if re.match(r"(?i)^\s*(?:import |from |def |class |print\(|#)", raw):
        return raw
    return None


def _static_deny(code: str) -> str | None:
    if _DENY_RE.search(code):
        return "API / motif interdit (open/exec/os/sys/…)"
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"SyntaxError : {exc}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Attribute):
            # foo.__dict__ etc.
            if str(getattr(node, "attr", "")).startswith("__"):
                return "Accès attribut dunder interdit"
    return None


def _load_script(user_id: str, path: str) -> tuple[str | None, str | None, str | None]:
    """Lit un .py autorisé via file_ops. Retourne (src, abs_path, error)."""
    raw = (path or "").strip().strip("\"'")
    if not raw:
        return None, None, "chemin vide"
    if not raw.lower().endswith(".py"):
        return None, None, "seul un fichier .py est accepté"
    try:
        from tools.file_ops import _resolve, read_local_file

        resolved = _resolve(raw, user_id=user_id)
        out = read_local_file(user_id, path=str(resolved), max_chars=_MAX_CHARS)
        if not out.get("ok"):
            return None, str(resolved), str(out.get("error") or "lecture impossible")
        rows = out.get("data") or []
        text = ""
        if rows and isinstance(rows[0], dict):
            text = str(rows[0].get("text") or "")
        if not text.strip():
            return None, str(resolved), "fichier vide"
        return text, str(resolved), None
    except Exception as exc:
        return None, None, str(exc)


def run_python(
    user_id: str = DEFAULT_USER_ID,
    *,
    code: str | None = None,
    path: str | None = None,
    content: str | None = None,
    query: str | None = None,
    timeout_s: float | None = None,
    **_extra,
) -> dict[str, Any]:
    """Exécute un snippet ou un fichier .py sandboxé. Retourne stdout / stderr."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    src = (code or "").strip()
    used_path: str | None = (path or "").strip() or None

    # Console style shell : « python foo.py »
    if src and not used_path:
        m = _SHELL_FILE_RE.match(src)
        if m:
            used_path = m.group(1)
            src = ""

    if used_path and not src:
        loaded, abs_path, err = _load_script(uid, used_path)
        if err or not loaded:
            return {
                "ok": False,
                "error": err or "lecture fichier échouée",
                "path": abs_path or used_path,
                "hint": "Ouvre le .py dans l’éditeur puis « Exécuter le fichier », "
                "ou colle le code source (pas une commande shell).",
            }
        src = loaded
        used_path = abs_path or used_path

    if not src:
        src = extract_python_code(content) or extract_python_code(query) or ""
    src = src.strip()
    if not src:
        return {
            "ok": False,
            "error": "aucun code Python fourni (fichier .py, fence ```python, ou code=)",
            "hint": "Bouton « Exécuter le fichier » ou colle le source — pas `python fichier.py` en shell libre.",
        }
    if len(src) > _MAX_CHARS:
        return {
            "ok": False,
            "error": f"code trop long ({len(src)} > {_MAX_CHARS})",
        }

    forbidden = _check_imports(src, _ALLOWED_IMPORTS_BASE)
    if forbidden:
        return {
            "ok": False,
            "verdict": "blocked",
            "error": f"Modules non autorisés : {', '.join(forbidden)}",
            "forbidden_modules": forbidden,
            "code": src[:500],
        }

    deny = _static_deny(src)
    if deny:
        return {
            "ok": False,
            "verdict": "blocked",
            "error": deny,
            "code": src[:500],
        }

    timeout = float(timeout_s if timeout_s is not None else _TIMEOUT)
    timeout = max(0.5, min(timeout, 15.0))

    # -I : ignore user site ; environnement minimal
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": "",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
    }
    start = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", src],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            cwd="/tmp",
        )
        duration_ms = round((time.monotonic() - start) * 1000.0, 1)
        stdout = (proc.stdout or "")[:4000]
        stderr = (proc.stderr or "")[:4000]
        ok = proc.returncode == 0
        return {
            "ok": ok,
            "verdict": "passed" if ok else "failed",
            "stdout": stdout,
            "stderr": stderr,
            "returncode": proc.returncode,
            "duration_ms": duration_ms,
            "code": src[:500],
            "path": used_path,
            "user_id": uid,
            "data": [{"stdout": stdout, "stderr": stderr}] if stdout or stderr else [],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "verdict": "timeout",
            "error": f"Délai dépassé ({timeout} s)",
            "stdout": "",
            "stderr": f"timeout {timeout}s",
            "duration_ms": round((time.monotonic() - start) * 1000.0, 1),
            "code": src[:500],
            "path": used_path,
        }
    except Exception as exc:
        return {
            "ok": False,
            "verdict": "failed",
            "error": str(exc),
            "stdout": "",
            "stderr": str(exc),
            "code": src[:500],
            "path": used_path,
        }
