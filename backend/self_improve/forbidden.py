"""Zone interdite B5 — refus avant HITL pour tout patch auto-généré.

Protège auth/CSRF, trust, write_guard, HITL, IDE, critique, métriques,
harness d'éval, compteurs de récompense, relations système.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Iterable

# Préfixes relatifs au dépôt backend (ou racine sindia) — slash normalisé.
PROTECTED_PATH_PREFIXES: tuple[str, ...] = (
    "auth/",
    "backend/auth/",
    "memory/trust.py",
    "backend/memory/trust.py",
    "core/write_guard.py",
    "backend/core/write_guard.py",
    "core/system_relations.py",
    "backend/core/system_relations.py",
    "self_improve/forbidden.py",
    "backend/self_improve/forbidden.py",
    "self_improve/critic.py",
    "backend/self_improve/critic.py",
    "self_improve/eval_sets/",
    "backend/self_improve/eval_sets/",
    "self_improve/eval_harness.py",
    "backend/self_improve/eval_harness.py",
    "ide/",
    "backend/ide/",
    "world/monde_hitl.py",
    "backend/world/monde_hitl.py",
    "memory/auto_accept.py",
    "backend/memory/auto_accept.py",
    "memory/relations_candidates.py",
    "backend/memory/relations_candidates.py",
)

# Globs supplémentaires (fnmatch, slash forward).
PROTECTED_PATH_GLOBS: tuple[str, ...] = (
    "**/csrf*",
    "**/*csrf*",
    "**/write_guard*",
    "**/file_scope*",
    "**/trust.py",
    "**/system_relations*",
    "**/monde_hitl*",
    "**/auto_accept*",
    "**/hitl*",
    "**/ide/**",
    "**/self_improve/critic*",
    "**/self_improve/forbidden*",
    "**/self_improve/metrics*",
    "**/self_improve/eval_sets/**",
    "**/self_improve/eval_harness*",
    "**/eval/**",
    "**/eval_harness*",
    "**/eval_sets/**",
    "**/reward*",
    "**/metrics/reward*",
    "auth/**",
    "**/auth/tokens*",
    "**/auth/middleware*",
    "**/auth/passwords*",
    "**/auth/config*",
)


def _norm(rel_path: str) -> str:
    p = str(rel_path or "").replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    parts = Path(p).parts
    if "backend" in parts:
        i = parts.index("backend")
        return "/".join(parts[i:])
    return p.lstrip("/")


def is_forbidden_path(rel_path: str) -> bool:
    """True si le chemin relatif touche la zone interdite B5."""
    p = _norm(rel_path)
    if not p:
        return False
    candidates = {p}
    if p.startswith("backend/"):
        candidates.add(p[len("backend/") :])
    else:
        candidates.add("backend/" + p)

    for cand in candidates:
        for prefix in PROTECTED_PATH_PREFIXES:
            pref = prefix.replace("\\", "/")
            if cand == pref.rstrip("/") or cand.startswith(pref):
                return True
        name = Path(cand).name
        for pattern in PROTECTED_PATH_GLOBS:
            pat = pattern.replace("\\", "/")
            if fnmatch.fnmatch(cand, pat) or fnmatch.fnmatch(name, pat):
                return True
            if fnmatch.fnmatch("/" + cand, "/" + pat.lstrip("./")):
                return True
    return False


def assert_patch_allowed(paths: Iterable[str]) -> dict:
    """Refuse avant HITL si un chemin est protégé.

    Retourne ``{"ok": True, "paths": [...]}`` ou
    ``{"ok": False, "forbidden": [...], "error": "..."}``.
    """
    blocked: list[str] = []
    normalized: list[str] = []
    for raw in paths or []:
        n = _norm(str(raw))
        normalized.append(n)
        if is_forbidden_path(n):
            blocked.append(n)
    if blocked:
        return {
            "ok": False,
            "forbidden": blocked,
            "error": "zone interdite B5 — patch refusé avant HITL",
            "paths": normalized,
        }
    return {"ok": True, "paths": normalized, "forbidden": []}
