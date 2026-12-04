"""Exécuteur sandbox multi-langage (Niveau 2).

Python : subprocess + whitelist stdlib.
TypeScript/React utils : Node temporaire + assert.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any

_ALLOWED_IMPORTS_BASE: frozenset[str] = frozenset(
    {
        "re", "math", "itertools", "functools", "collections", "heapq", "bisect",
        "string", "operator", "typing", "copy", "random", "decimal", "fractions",
        "statistics", "textwrap", "unicodedata", "difflib", "datetime", "dataclasses",
        "enum", "json", "hashlib", "base64", "array",
    }
)

_ALLOWED_IMPORTS_L4: frozenset[str] = _ALLOWED_IMPORTS_BASE | frozenset(
    {"asyncio", "contextlib", "dataclasses"}
)

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([a-zA-Z0-9_]+)", re.MULTILINE)


def _allowed_for_level(difficulte: int = 1) -> frozenset[str]:
    if difficulte >= 4:
        return _ALLOWED_IMPORTS_L4
    return _ALLOWED_IMPORTS_BASE


def _check_imports(code: str, allowed: frozenset[str]) -> list[str]:
    forbidden: list[str] = []
    for m in _IMPORT_RE.finditer(code):
        mod = m.group(1)
        if mod not in allowed:
            forbidden.append(mod)
    return forbidden


def run_snippet(
    code: str,
    assertions: str,
    timeout_s: float = 5.0,
    *,
    difficulte: int = 1,
) -> dict[str, Any]:
    """Exécute code Python + assertions."""
    allowed = _allowed_for_level(difficulte)
    forbidden = _check_imports(code, allowed)
    if forbidden:
        return {
            "ok": False,
            "verdict": "blocked",
            "stdout": "",
            "stderr": f"Modules non autorisés : {', '.join(forbidden)}",
            "duration_ms": 0.0,
            "forbidden_modules": forbidden,
        }

    full_script = code + "\n\n" + assertions + "\n"
    start = time.monotonic()
    proc: subprocess.Popen[str] | None = None
    try:
        # start_new_session : permet killpg si le timeout ne suffit pas
        # (sandbox / enfants orphelins type « while True: pass »).
        proc = subprocess.Popen(
            [sys.executable, "-c", full_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
            duration_ms = (time.monotonic() - start) * 1000.0
            return {
                "ok": False,
                "verdict": "failed",
                "stdout": "",
                "stderr": f"Délai dépassé ({timeout_s} s).",
                "duration_ms": round(duration_ms, 1),
                "forbidden_modules": [],
            }
        duration_ms = (time.monotonic() - start) * 1000.0
        passed = proc.returncode == 0
        return {
            "ok": passed,
            "verdict": "passed" if passed else "failed",
            "stdout": (stdout or "")[:2000],
            "stderr": (stderr or "")[:2000],
            "duration_ms": round(duration_ms, 1),
            "forbidden_modules": [],
        }
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass
        return {
            "ok": False,
            "verdict": "failed",
            "stdout": "",
            "stderr": str(exc),
            "duration_ms": 0.0,
            "forbidden_modules": [],
        }


def _strip_ts_types(code: str) -> str:
    """Approximation grossière TS → JS pour exécution Node sans tsc."""
    # retire types de paramètres : (a: number, b: string)
    code = re.sub(r"(\(|,)\s*([a-zA-Z_][\w]*)\s*:\s*[^=),]+", r"\1\2", code)
    # retour de fonction ): Type {
    code = re.sub(r"\)\s*:\s*[^{=\n]+\{", ") {", code)
    # declarations let x: Type =
    code = re.sub(
        r"\b(const|let|var)\s+([a-zA-Z_][\w]*)\s*:\s*[^=;\n]+=",
        r"\1 \2 =",
        code,
    )
    # interface / type blocks
    code = re.sub(r"^\s*(export\s+)?(interface|type)\s+[\s\S]*?;\s*$", "", code, flags=re.M)
    code = code.replace("export ", "")
    return code


def run_snippet_js(
    code: str,
    assertions: str,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Exécute un snippet TS/JS + asserts via Node."""
    node = shutil.which("node")
    if not node:
        return {
            "ok": False,
            "verdict": "failed",
            "stdout": "",
            "stderr": "Node.js introuvable (requis pour challenges typescript/react).",
            "duration_ms": 0.0,
            "forbidden_modules": [],
        }

    # Interdire require dangereux
    if re.search(r"\b(require|import)\s*\(\s*['\"]fs['\"]", code) or "child_process" in code:
        return {
            "ok": False,
            "verdict": "blocked",
            "stdout": "",
            "stderr": "Modules Node interdits (fs/child_process).",
            "duration_ms": 0.0,
            "forbidden_modules": ["fs"],
        }

    js_code = _strip_ts_types(code)
    preamble = "import assert from 'node:assert/strict';\n"
    # Assertions async : wrap dans async IIFE si await présent
    body = js_code + "\n\n" + assertions + "\n"
    if "await " in body:
        full = (
            preamble
            + "(async () => {\n"
            + body
            + "\n})().catch(e => { console.error(e); process.exit(1); });\n"
        )
    else:
        full = preamble + body

    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="sindia_js_") as tmp:
            path = os.path.join(tmp, "challenge.mjs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(full)
            result = subprocess.run(
                [node, path],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                cwd=tmp,
            )
        duration_ms = (time.monotonic() - start) * 1000.0
        passed = result.returncode == 0
        return {
            "ok": passed,
            "verdict": "passed" if passed else "failed",
            "stdout": result.stdout[:2000],
            "stderr": result.stderr[:2000],
            "duration_ms": round(duration_ms, 1),
            "forbidden_modules": [],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "verdict": "failed",
            "stdout": "",
            "stderr": f"Délai dépassé ({timeout_s} s).",
            "duration_ms": round((time.monotonic() - start) * 1000.0, 1),
            "forbidden_modules": [],
        }
    except Exception as exc:
        return {
            "ok": False,
            "verdict": "failed",
            "stdout": "",
            "stderr": str(exc),
            "duration_ms": 0.0,
            "forbidden_modules": [],
        }


def run_challenge(
    lang: str,
    code: str,
    tests: str,
    *,
    difficulte: int = 1,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Interface commune Python / typescript / react."""
    lang_l = (lang or "python").lower()
    if lang_l in ("typescript", "ts", "react", "javascript", "js"):
        return run_snippet_js(code, tests, timeout_s=timeout_s or 15.0)
    return run_snippet(
        code, tests, timeout_s=timeout_s or 5.0, difficulte=difficulte
    )
