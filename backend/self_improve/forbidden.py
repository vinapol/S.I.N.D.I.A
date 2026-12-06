"""Zone interdite B5 — refus avant HITL pour tout patch auto-généré.

Allowlist stricte d'écriture auto :
  - ``tools/user/`` uniquement (helpers / outils générés)

Tout le reste est refusé (y compris ``world/**``, ``executors``, boucles
de récompense, ``self_improve/**``, auth, IDE, tests, CI, env, docker…).

``_norm`` : posixpath.normpath + casefold à la comparaison ; refuse ``..``,
absolu, vide, segment ``backend`` *au milieu* du chemin
(ex. ``tests/backend/…``), et échappement symlink hors racine dépôt.

Diff : chemins ``+++``/``---``, renames, **copy from/to**, modes symlink
(``120000``).
"""

from __future__ import annotations

import fnmatch
import logging
import posixpath
import re
from pathlib import Path
from typing import Iterable

_LOG = logging.getLogger("sindia.self_improve.forbidden")

# Seul préfixe autorisé pour auto-patches.
ALLOWED_WRITE_PREFIXES: tuple[str, ...] = (
    "tools/user/",
    "backend/tools/user/",
)

# Préfixes toujours protégés (défense en profondeur hors allowlist).
PROTECTED_PATH_PREFIXES: tuple[str, ...] = (
    "auth/",
    "backend/auth/",
    "app/",
    "backend/app/",
    "world/",
    "backend/world/",
    "api/",
    "backend/api/",
    "self_improve/",
    "backend/self_improve/",
    "ide/",
    "backend/ide/",
    "tests/",
    "backend/tests/",
    ".github/",
    "migrations/",
    "backend/migrations/",
    "docker/",
    "backend/docker/",
    "memory/",
    "backend/memory/",
    "core/",
    "backend/core/",
    "tools/ide_tools.py",
    "backend/tools/ide_tools.py",
    "tools/run_python.py",
    "backend/tools/run_python.py",
    "tools/registry.py",
    "backend/tools/registry.py",
)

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
    "**/executors*",
    "**/decision.py",
    "**/action_stats*",
    "**/daily_objectives*",
    "**/loop_learn*",
    "auth/**",
    "**/auth/**",
    "**/world/**",
    "**/factory.py",
    "**/middleware*",
    "**/ide_tools*",
    "**/run_python*",
    "**/tool_request*",
    "**/test_self_*",
    "tests/**",
    "**/requirements*.txt",
    "requirements*",
    "**/.env*",
    ".env*",
    "**/Dockerfile*",
    "**/docker-compose*",
    "**/migrations/**",
    "**/.github/**",
    "**/conftest.py",
)

_DIFF_PLUS_RE = re.compile(r"^\+\+\+\s+(?:b/)?(.+)$", re.M)
_DIFF_MINUS_RE = re.compile(r"^---\s+(?:a/)?(.+)$", re.M)
_DIFF_RENAME_FROM_RE = re.compile(r"^rename from\s+(.+)$", re.M)
_DIFF_RENAME_TO_RE = re.compile(r"^rename to\s+(.+)$", re.M)
_DIFF_COPY_FROM_RE = re.compile(r"^copy from\s+(.+)$", re.M)
_DIFF_COPY_TO_RE = re.compile(r"^copy to\s+(.+)$", re.M)
_DIFF_GIT_HEADER_RE = re.compile(r"^diff --git\s+a/(.+?)\s+b/(.+)$", re.M)
_DIFF_SYMLINK_MODE_RE = re.compile(r"^(?:new |old )?file mode 120000\s*$", re.M)


def _repo_roots() -> tuple[Path, ...]:
    here = Path(__file__).resolve()
    backend = here.parents[1]
    sindia = here.parents[2]
    return (backend, sindia)


def _is_absolute_path(p: str) -> bool:
    if not p:
        return False
    if p.startswith("/") or p.startswith("\\"):
        return True
    if len(p) >= 2 and p[1] == ":" and p[0].isalpha():
        return True
    return posixpath.isabs(p)


def _leading_backend_only(parts: tuple[str, ...]) -> tuple[str, ...] | None:
    """Garde ``backend/...`` en tête ; refuse ``*/backend/...`` (évasion CI/tests)."""
    if not parts:
        return None
    lowered = [p.casefold() for p in parts]
    # Segment backend au milieu ou ailleurs qu'en tête → trompeur
    if "backend" in lowered[1:]:
        return None
    return parts


def _norm(rel_path: str) -> str | None:
    """Normalise un chemin relatif ; ``None`` si invalide / dangereux."""
    raw = str(rel_path or "").replace("\\", "/").strip()
    if not raw or raw in (".", "./"):
        return None
    if _is_absolute_path(raw):
        return None
    if "\x00" in raw:
        return None

    while raw.startswith("./"):
        raw = raw[2:]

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

    parts = _leading_backend_only(parts)
    if parts is None:
        return None

    out = "/".join(parts)
    if not out:
        return None

    for root in _repo_roots():
        candidate = root / out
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
            return True
    return False


def is_forbidden_path(rel_path: str) -> bool:
    """True si hors allowlist, invalide, ou touche une zone protégée."""
    p = _norm(rel_path)
    if not p:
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
    """Refuse avant HITL si un chemin est protégé / hors allowlist / invalide."""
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
    """Chemins touchés : +++/---, renames, **copy from/to**, headers git, symlinks."""
    text = patch_text or ""
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        s = (raw or "").strip()
        if not s or s == "/dev/null":
            return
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
    for m in _DIFF_COPY_FROM_RE.finditer(text):
        _add(m.group(1))
    for m in _DIFF_COPY_TO_RE.finditer(text):
        _add(m.group(1))
    for m in _DIFF_GIT_HEADER_RE.finditer(text):
        _add(m.group(1))
        _add(m.group(2))

    # Si un hunk symlink apparaît sans chemin déjà capturé, on marque le
    # fichier du dernier header git (déjà ajouté). Rien de plus à faire.
    _ = _DIFF_SYMLINK_MODE_RE
    return found
