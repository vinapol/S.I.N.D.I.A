"""Exécuteur Python du chat SINDIA.

L'exécution sur l'hôte est désactivée. Une liste noire (regex ou AST) ne
suffit pas : les contournements (`import` après `;`, `random._os`,
`getattr` reconstruit) lancent du code avec les droits du backend.
Aucun snippet n'est passé à `python -c`.
"""

from __future__ import annotations

import ast
import os
import re
from typing import Any

from exploration.code_runner import _ALLOWED_IMPORTS_BASE, _check_imports
from core.identity import DEFAULT_USER_ID

_MAX_CHARS = int(os.getenv("PYTHON_EXEC_MAX_CHARS") or "8000")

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
        }

    deny = _static_deny(src)
    if deny:
        return {
            "ok": False,
            "verdict": "blocked",
            "error": deny,
        }

    # Chemin IDE sandbox si activé + backend dispo ; sinon refus hôte.
    ide_out = _try_run_via_ide(src, user_id=uid, timeout_s=timeout_s)
    if ide_out is not None:
        # Ne pas renvoyer le source au client (fuite / prompt injection).
        ide_out["path"] = used_path
        ide_out["user_id"] = uid
        ide_out.pop("code", None)
        return ide_out

    del timeout_s
    return {
        "ok": False,
        "verdict": "disabled",
        "error": (
            "Exécution Python arbitraire désactivée : une liste noire ne "
            "peut pas isoler le processus hôte. Aucun code n'est lancé."
        ),
        "stdout": "",
        "stderr": "",
        "path": used_path,
        "user_id": uid,
    }


def _try_run_via_ide(
    src: str,
    *,
    user_id: str = "",
    timeout_s: float | None = None,
) -> dict[str, Any] | None:
    """Enqueue HITL ou exécute dans un workspace IDE éphémère."""
    try:
        from ide import config
        from ide.service import get_ide_service
    except Exception:
        return None

    if not config.IDE_ENABLED:
        return None

    try:
        svc = get_ide_service()
        if not svc.enabled or svc.get_backend() is None:
            return None
    except Exception:
        return None

    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID

    # Même politique HITL que ide_exec : file d'approbation → modal.
    if getattr(config, "IDE_REQUIRE_HITL", True):
        try:
            from ide import approvals

            queued = approvals.enqueue(
                uid,
                "run_python",
                slug="",
                args={"code": src, "timeout_s": timeout_s},
            )
            return {
                "ok": False,
                "verdict": "needs_hitl",
                "error": "run_python via IDE requiert une approbation HITL",
                "stdout": "",
                "stderr": "",
                "via": "ide",
                "needs_hitl": True,
                "status": "needs_hitl",
                "hitl_pending": True,
                "approval_id": queued.get("id"),
                "kind": "run_python",
            }
        except Exception:
            return {
                "ok": False,
                "verdict": "needs_hitl",
                "error": "run_python via IDE requiert une approbation HITL",
                "stdout": "",
                "stderr": "",
                "via": "ide",
                "needs_hitl": True,
                "status": "needs_hitl",
            }

    return execute_approved_ide_python(
        code=src, user_id=uid, timeout_s=timeout_s
    )


def execute_approved_ide_python(
    *,
    code: str,
    user_id: str = "",
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Exécution post-HITL (ou HITL off) dans un workspace éphémère."""
    try:
        from ide import config
        from ide.service import get_ide_service
        from memory.trust import wrap_untrusted_data
    except Exception:
        return {
            "ok": False,
            "verdict": "ide_error",
            "error": "exécution IDE indisponible",
            "stdout": "",
            "stderr": "",
            "via": "ide",
        }

    try:
        svc = get_ide_service()
        if not svc.enabled or svc.get_backend() is None:
            return {
                "ok": False,
                "verdict": "ide_error",
                "error": "IDE indisponible",
                "stdout": "",
                "stderr": "",
                "via": "ide",
            }

        import time
        import uuid

        uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
        src = (code or "").strip()
        if not src:
            return {
                "ok": False,
                "verdict": "ide_error",
                "error": "code vide",
                "stdout": "",
                "stderr": "",
                "via": "ide",
            }
        if len(src) > _MAX_CHARS:
            return {
                "ok": False,
                "verdict": "blocked",
                "error": f"code trop long ({len(src)} > {_MAX_CHARS})",
                "stdout": "",
                "stderr": "",
                "via": "ide",
            }

        slug = f"pyrun-{uuid.uuid4().hex[:12]}"
        max_to = float(getattr(config, "IDE_EXEC_TIMEOUT_S", 120) or 120)
        to = max_to if timeout_s is None else min(float(timeout_s), max_to)
        created = svc.create_workspace(slug, user_id=uid)
        if created.get("status") != "ok":
            return {
                "ok": False,
                "verdict": "ide_error",
                "error": "création workspace IDE échouée",
                "stdout": "",
                "stderr": "",
                "via": "ide",
            }

        rel = f"_snippet_{int(time.time())}.py"
        try:
            written = svc.write_file(slug, rel, src, user_id=uid)
            if written.get("status") != "ok":
                return {
                    "ok": False,
                    "verdict": "ide_error",
                    "error": "écriture snippet échouée",
                    "stdout": "",
                    "stderr": "",
                    "via": "ide",
                }

            ex = svc.exec(
                slug,
                ["python3", rel],
                cwd=".",
                timeout_s=to,
                user_id=uid,
            )
            stdout = str(ex.get("stdout") or "")
            stderr = str(ex.get("stderr") or "")
            exit_code = ex.get("exit_code")
            ok = ex.get("status") == "ok" and exit_code == 0
            return {
                "ok": ok,
                "status": "ok" if ok else "error",
                "verdict": "ok" if ok else "ide_exec",
                "error": None if ok else "exécution IDE échouée",
                "stdout": wrap_untrusted_data(stdout, source="ide") if stdout else "",
                "stderr": wrap_untrusted_data(stderr, source="ide") if stderr else "",
                "exit_code": exit_code,
                "via": "ide",
            }
        finally:
            try:
                svc.delete_workspace(slug, confirm=True, user_id=uid)
            except Exception:
                pass
            try:
                from ide.paths import workspace_dir

                wdir = workspace_dir(slug, user_id=uid)
                if wdir.is_dir():
                    import shutil

                    shutil.rmtree(wdir, ignore_errors=True)
            except Exception:
                pass
    except Exception:  # noqa: BLE001
        return {
            "ok": False,
            "verdict": "ide_error",
            "error": "exécution IDE indisponible",
            "stdout": "",
            "stderr": "",
            "via": "ide",
        }
