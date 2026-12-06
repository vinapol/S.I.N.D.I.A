"""Zone interdite B5 — refus avant HITL pour tout patch auto-généré.

Politique d'écriture auto (allowlist) :
  - ``tools/user/`` : outils générés / helpers
  - ``world/`` hors modules HITL / stats / tool_request (liste noire locale)

Tout le reste est refusé : ``self_improve/**``, auth, IDE, factory, middleware,
``ide_tools``, ``run_python``, ``action_stats``, ``tool_request``, tests
``test_self_*``, ``.github/``, ``requirements*``, ``.env*``, docker, migrations.

``_norm`` : posixpath.normpath + casefold à la comparaison ; refuse ``..``,
chemins absolus, vide après norm, et échappement symlink hors racine dépôt.
"""

from __future__ import annotations

import fnmatch
import logging
import os
import posixpath
import re
from pathlib import Path
from typing import Iterable

_LOG = logging.getLogger("sindia.self_improve.forbidden")

# Préfixes relatifs autorisés pour auto-patches (slash forward, sans leading /).
ALLOWED_WRITE_PREFIXES: tuple[str, ...] = (
    "tools/user/",
    "backend/tools/user/",
    "world/",
    "backend/world/",
)

# Sous-chemins world/ toujours interdits (HITL / stats / demandes outils).
WORLD_FORBIDDEN_SUFFIXES: tuple[str, ...] = (
    "monde_hitl.py",
    "tool_request.py",
    "action_stats.py",
    "sequences.py",
)

# Préfixes relatifs au dépôt backend (ou racine sindia) — slash normalisé.
PROTECTED_PATH_PREFIXES: tuple[str, ...] = (
    "auth/",
    "backend/auth/",
    "app/",
    "backend/app/",
    "api/_deps.py",
    "backend/api/_deps.py",
    "memory/trust.py",
    "backend/memory/trust.py",
    "core/write_guard.py",
    "backend/core/write_guard.py",
    "core/system_relations.py",
    "backend/core/system_relations.py",
    "self_improve/",
    "backend/self_improve/",
    "ide/",
    "backend/ide/",
    "tools/ide_tools.py",
    "backend/tools/ide_tools.py",
    "tools/run_python.py",
    "backend/tools/run_python.py",
    "world/monde_hitl.py",
    "backend/world/monde_hitl.py",
    "world/tool_request.py",
    "backend/world/tool_request.py",
    "world/action_stats.py",
    "backend/world/action_stats.py",
    "memory/auto_accept.py",
    "backend/memory/auto_accept.py",
    "memory/relations_candidates.py",
    "backend/memory/relations_candidates.py",
    "tests/",
    "backend/tests/",
    ".github/",
    "migrations/",
    "backend/migrations/",
    "docker/",
    "backend/docker/",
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
    "**/self_improve/**",
    "**/eval/**",
    "**/eval_harness*",
    "**/eval_sets/**",
    "**/reward*",
    "**/metrics/reward*",
    "auth/**",
    "**/auth/**",
    "**/factory.py",
    "**/middleware*",
    "**/ide_tools*",
    "**/run_python*",
    "**/tool_request*",
    "**/action_stats*",
    "**/test_self_*",
    "tests/test_self_*",
    "**/requirements*.txt",
    "requirements*",
    "**/.env*",
    ".env*",
    "**/Dockerfile*",
    "**/docker-compose*",
    "**/migrations/**",
    "**/.github/**",
)

_DIFF_PLUS_RE = re.compile(r"^\+\+\+\s+(?:b/)?(.+)$", re.M)
_DIFF_MINUS_RE = re.compile(r"^---\s+(?:a/)?(.+)$", re.M)
_DIFF_RENAME_FROM_RE = re.compile(r"^rename from\s+(.+)$", re.M)
_DIFF_RENAME_TO_RE = re.compile(r"^rename to\s+(.+)$", re.M)
_DIFF_DELETE_RE = re.compile(r"^deleted file mode\s+\d+\s*$", re.M)


def _repo_roots() -> tuple[Path, ...]:
    """Racines candidates : backend/ et parent sindia/."""
    here = Path(__file__).resolve()
    backend = here.parents[1]
    sindia = here.parents[2]
    return (backend, sindia)


def _is_absolute_path(p: str) -> bool:
    if not p:
        return False
    if p.startswith("/") or p.startswith("\\"):
        return True
    # Windows drive
    if len(p) >= 2 and p[1] == ":" and p[0].isalpha():
        return True
    return posixpath.isabs(p)


def _strip_backend_prefix_parts(parts: tuple[str, ...]) -> tuple[str, ...]:
    if "backend" in parts:
        i = parts.index("backend")
        return parts[i:]
    return parts


def _norm(rel_path: str) -> str | None:
    """Normalise un chemin relatif ; ``None`` si invalide / dangereux.

    - slash forward, strip
    - refuse absolu / vide
    - ``posixpath.normpath`` ; refuse si ``..`` reste
    - résout sous racine dépôt si le fichier existe ; refuse symlink escape
    - forme retournée sans casefold (casefold à la comparaison)
    """
    raw = str(rel_path or "").replace("\\", "/").strip()
    if not raw or raw in (".", "./"):
        return None
    if _is_absolute_path(raw):
        return None
    # Refuse null bytes
    if "\x00" in raw:
        return None

    while raw.startswith("./"):
        raw = raw[2:]

    # Refuse explicit .. segments before / after norm
    if any(part == ".." for part in raw.split("/")):
        # Still run normpath — if .. remains or escapes, reject
        pass

    normalized = posixpath.normpath(raw)
    if normalized in (".", "") or normalized.startswith("../") or normalized == "..":
        return None
    if _is_absolute_path(normalized):
        return None
    if ".." in normalized.split("/"):
        return None

    parts = tuple(p for p in normalized.split("/") if p and p != ".")
    if not parts:
        return None
    if any(p == ".." for p in parts):
        return None

    parts = _strip_backend_prefix_parts(parts)
    out = "/".join(parts)
    if not out:
        return None

    # Résolution symlink sous racine dépôt (si le chemin existe)
    for root in _repo_roots():
        candidate = root / out
        # Aussi essayer sans préfixe backend/
        alt = root / out.removeprefix("backend/")
        for cand in (candidate, alt):
            try:
                if cand.exists() or cand.is_symlink():
                    resolved = cand.resolve()
                    root_res = root.resolve()
                    try:
                        resolved.relative_to(root_res)
                    except ValueError:
                        _LOG.warning("forbidden: symlink escape %s → %s", out, resolved)
                        return None
            except OSError:
                return None

    return out


def _cmp(p: str) -> str:
    return p.casefold()


def _under_allowed_write(p: str) -> bool:
    cf = _cmp(p)
    for prefix in ALLOWED_WRITE_PREFIXES:
        pref = _cmp(prefix)
        if cf == pref.rstrip("/") or cf.startswith(pref):
            # world/ : exclure modules HITL / stats
            base = p.removeprefix("backend/")
            if _cmp(base).startswith("world/") or cf.startswith(_cmp("world/")):
                name = Path(base).name.casefold()
                if name in {s.casefold() for s in WORLD_FORBIDDEN_SUFFIXES}:
                    return False
            return True
    return False


def is_forbidden_path(rel_path: str) -> bool:
    """True si le chemin relatif touche la zone interdite B5 ou hors allowlist."""
    p = _norm(rel_path)
    if not p:
        # Chemin invalide / traversal → traité comme interdit
        return True

    if not _under_allowed_write(p):
        return True

    candidates = {p, _cmp(p)}
    if p.startswith("backend/"):
        candidates.add(p[len("backend/") :])
        candidates.add(_cmp(p[len("backend/") :]))
    else:
        candidates.add("backend/" + p)
        candidates.add(_cmp("backend/" + p))

    for cand in set(candidates):
        cand_cf = _cmp(cand)
        for prefix in PROTECTED_PATH_PREFIXES:
            pref = prefix.replace("\\", "/")
            pref_cf = _cmp(pref)
            if cand_cf == pref_cf.rstrip("/") or cand_cf.startswith(pref_cf):
                return True
        name = Path(cand).name
        for pattern in PROTECTED_PATH_GLOBS:
            pat = pattern.replace("\\", "/")
            if fnmatch.fnmatch(cand, pat) or fnmatch.fnmatch(name, pat):
                return True
            if fnmatch.fnmatch(cand_cf, _cmp(pat)) or fnmatch.fnmatch(_cmp(name), _cmp(pat)):
                return True
            if fnmatch.fnmatch("/" + cand, "/" + pat.lstrip("./")):
                return True
    return False


def assert_patch_allowed(paths: Iterable[str]) -> dict:
    """Refuse avant HITL si un chemin est protégé / hors allowlist / invalide.

    Retourne ``{"ok": True, "paths": [...]}`` ou
    ``{"ok": False, "forbidden": [...], "error": "..."}``.
    """
    blocked: list[str] = []
    normalized: list[str] = []
    for raw in paths or []:
        n = _norm(str(raw))
        if n is None:
            label = str(raw) or "(empty)"
            blocked.append(label)
            normalized.append(label)
            continue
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


def paths_from_unified_diff(patch_text: str) -> list[str]:
    """Extrait les chemins touchés d'un diff unifié (``+++ b/…``, renames, suppressions)."""
    text = patch_text or ""
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        s = (raw or "").strip()
        if not s or s == "/dev/null":
            return
        # Strip optional timestamps / tabs from git diff headers
        s = s.split("\t", 1)[0].strip()
        if s.startswith("b/") or s.startswith("a/"):
            s = s[2:]
        key = s.casefold()
        if key not in seen:
            seen.add(key)
            found.append(s)

    for m in _DIFF_PLUS_RE.finditer(text):
        _add(m.group(1))
    for m in _DIFF_MINUS_RE.finditer(text):
        _add(m.group(1))
    for m in _DIFF_RENAME_FROM_RE.finditer(text):
        _add(m.group(1))
    for m in _DIFF_RENAME_TO_RE.finditer(text):
        _add(m.group(1))

    # Suppressions sans +++ utile : déjà couvertes par --- a/
    _ = _DIFF_DELETE_RE  # documenté ; --- lines handled above
    return found
