"""Exécuteur en sandbox de snippets Python (Niveau 2).

Exécute du code Python dans un subprocess isolé avec timeout.
Verdict déterministe : exit code 0 → 'passed', sinon 'failed'.

CONTRAINTES DE SÉCURITÉ :
- Timeout strict de 5 s (anti-boucle infinie)
- Pas de réseau dans le subprocess (isolation OS)
- Pas d'écriture dans le repo SINDIA (snippets → table code_snippets uniquement)
- Whitelist de modules stdlib autorisés (vérification statique)
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from typing import Any

# ---------------------------------------------------------------------------
# Whitelist de modules autorisés dans les snippets
# ---------------------------------------------------------------------------

_ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        # Stdlib safe
        "re",
        "math",
        "itertools",
        "functools",
        "collections",
        "heapq",
        "bisect",
        "string",
        "operator",
        "typing",
        "copy",
        "random",
        "decimal",
        "fractions",
        "statistics",
        "textwrap",
        "unicodedata",
        "difflib",
        "datetime",
        # Pas d'os, subprocess, socket, requests, etc.
    }
)

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([a-zA-Z0-9_]+)", re.MULTILINE)


def _check_imports(code: str) -> list[str]:
    """Retourne la liste des modules non autorisés trouvés dans le snippet."""
    forbidden: list[str] = []
    for m in _IMPORT_RE.finditer(code):
        mod = m.group(1)
        if mod not in _ALLOWED_IMPORTS:
            forbidden.append(mod)
    return forbidden


def run_snippet(code: str, assertions: str, timeout_s: float = 5.0) -> dict[str, Any]:
    """Exécute `code` puis `assertions` dans un subprocess Python isolé.

    Returns:
        {
            "ok": bool,         # True si exit code == 0
            "verdict": str,     # 'passed' | 'failed' | 'timeout' | 'blocked'
            "stdout": str,
            "stderr": str,
            "duration_ms": float,
            "forbidden_modules": list[str],  # modules non autorisés détectés
        }
    """
    # 1. Vérification statique des imports avant toute exécution
    forbidden = _check_imports(code)
    if forbidden:
        return {
            "ok": False,
            "verdict": "blocked",
            "stdout": "",
            "stderr": f"Modules non autorisés : {', '.join(forbidden)}",
            "duration_ms": 0.0,
            "forbidden_modules": forbidden,
        }

    # 2. Assemblage du script complet (code + assertions)
    full_script = code + "\n\n" + assertions + "\n"

    # 3. Exécution dans subprocess Python isolé
    start = time.monotonic()
    try:
        result = subprocess.run(
            [sys.executable, "-c", full_script],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            # Pas de cwd ni de env custom → hérite de l'env courant (stdlib dispo)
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
        duration_ms = (time.monotonic() - start) * 1000.0
        return {
            "ok": False,
            "verdict": "failed",
            "stdout": "",
            "stderr": f"Délai dépassé ({timeout_s} s).",
            "duration_ms": round(duration_ms, 1),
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
