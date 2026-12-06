"""Helpers partagés pour le filtrage d'imports Python (tools/run_python).

Plus d'exécution autonome de challenges / snippets (N2 retiré).
"""

from __future__ import annotations

import re

_ALLOWED_IMPORTS_BASE: frozenset[str] = frozenset(
    {
        "re", "math", "itertools", "functools", "collections", "heapq", "bisect",
        "string", "operator", "typing", "copy", "random", "decimal", "fractions",
        "statistics", "textwrap", "unicodedata", "difflib", "datetime", "dataclasses",
        "enum", "json", "hashlib", "base64", "array",
    }
)

_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([a-zA-Z0-9_]+)", re.MULTILINE)


def _check_imports(code: str, allowed: frozenset[str]) -> list[str]:
    forbidden: list[str] = []
    for m in _IMPORT_RE.finditer(code):
        mod = m.group(1)
        if mod not in allowed:
            forbidden.append(mod)
    return forbidden
