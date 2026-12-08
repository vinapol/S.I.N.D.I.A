"""Zone interdite B5 — refus avant HITL pour tout patch auto-généré.

Allowlist stricte d'écriture auto :
  - ``tools/user/`` (helpers / outils générés)
  - fichiers ``world/`` **nommés** explicitement (hors boucle de récompense)

Toujours refusés sous ``world/`` : ``__init__.py``, ``executors.py``,
``decision.py``, ``compare_outcome.py``, ``threshold_learning.py``.

``_norm`` : posixpath.normpath + casefold à la comparaison ; refuse ``..``,
absolu, vide, segment ``backend`` *au milieu* du chemin
(ex. ``tests/backend/…``), et échappement symlink hors racine dépôt.

Diff : ``diff --git``, ``+++``/``---``, renames, **copy** (refusées),
tout mode autre que ``100644`` (refusés), binaires (refusés). Symlinks
résolus puis recontrôlés via ``is_forbidden_path``.
"""

from __future__ import annotations

import fnmatch
import logging
import posixpath
import re
from pathlib import Path
from typing import Iterable

_LOG = logging.getLogger("sindia.self_improve.forbidden")

# Préfixes autorisés pour auto-patches.
ALLOWED_WRITE_PREFIXES: tuple[str, ...] = (
    "tools/user/",
    "backend/tools/user/",
)

# Fichiers world/ autorisés explicitement (pas de globs ouverts).
ALLOWED_WORLD_FILES: frozenset[str] = frozenset({
    "world/prediction.py",
    "world/predict.py",
    "world/plan.py",
    "world/plan_actions.py",
    "world/plan_learn.py",
    "world/state.py",
    "world/digest.py",
    "world/briefing.py",
    "world/day_goal.py",
    "world/day_status.py",
    "world/offer_classify.py",
    "world/offer_reply.py",
    "world/market_effort.py",
    "world/compose_graph.py",
    "world/graph_prior.py",
    "world/intent_graph.py",
    "world/simulate.py",
    "world/passive_transitions.py",
    "world/digital_state.py",
    "world/continuous.py",
    "world/code_learn.py",
    "world/code_prior.py",
    "world/code_syntax.py",
    "world/mail_learn.py",
    "world/tool_explore.py",
    "world/tool_index.py",
})

# Basenames world/ jamais autorisés (défense en profondeur).
FORBIDDEN_WORLD_BASENAMES: frozenset[str] = frozenset({
    "__init__.py",
    "executors.py",
    "decision.py",
    "compare_outcome.py",
    "threshold_learning.py",
    "monde_hitl.py",
    "action_stats.py",
    "action_models.py",
})

# Préfixes toujours protégés (défense en profondeur hors allowlist).
PROTECTED_PATH_PREFIXES: tuple[str, ...] = (
    "auth/",
    "backend/auth/",
    "app/",
    "backend/app/",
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
    # L2 — graines lexiques + chargeur (hors portée auto-patch)
    "lexicons/",
    "backend/lexicons/",
    "core/lexicons.py",
    "backend/core/lexicons.py",
    "core/lexicon_entries.py",
    "backend/core/lexicon_entries.py",
    "core/lexicon_commands.py",
    "backend/core/lexicon_commands.py",
    "core/lexicon_hitl.py",
    "backend/core/lexicon_hitl.py",
    "core/lexicon_llm.py",
    "backend/core/lexicon_llm.py",
    "memory/migrations/0038_lexicon_entries.sql",
    "backend/memory/migrations/0038_lexicon_entries.sql",
    # L4 — boucle autocritique lexiques
    "self_improve/lexicon_gaps.py",
    "backend/self_improve/lexicon_gaps.py",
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
    "**/compare_outcome*",
    "**/threshold_learning*",
    "**/action_stats*",
    "**/daily_objectives*",
    "**/loop_learn*",
    "auth/**",
    "**/auth/**",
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
    "**/lexicons/**",
    "**/lexicons.py",
    "**/lexicon_entries.py",
    "**/lexicon_commands.py",
    "**/lexicon_gaps.py",
    "**/lexicon_hitl.py",
    "**/lexicon_llm.py",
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
# Tout « mode NNNNNN » dans un diff git (new/old/deleted file mode, new/old mode).
_DIFF_ANY_MODE_RE = re.compile(
    r"(?:^|\n)(?:(?:new |old |deleted )?file mode |(?:new|old) mode )(\d+)\b",
)
_DIFF_BINARY_RE = re.compile(
    r"^Binary files .+ differ\s*$|"
    r"^GIT binary patch\s*$|"
    r"^literal \d+\s*$",
    re.M,
)
_ALLOWED_FILE_MODE = "100644"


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


def _bare(rel: str) -> str:
    p = rel.replace("\\", "/")
    if p.casefold().startswith("backend/"):
        return p[len("backend/") :]
    return p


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


def _world_variants(p: str) -> set[str]:
    bare = _bare(p)
    return {p, bare, "backend/" + bare if not bare.startswith("backend/") else bare}


def _is_allowed_world_file(p: str) -> bool:
    name = Path(p).name
    if name.casefold() in {b.casefold() for b in FORBIDDEN_WORLD_BASENAMES}:
        return False
    variants = {_cmp(v) for v in _world_variants(p)}
    allowed = {_cmp(a) for a in ALLOWED_WORLD_FILES} | {
        _cmp("backend/" + a) for a in ALLOWED_WORLD_FILES
    }
    return bool(variants & allowed)


def _under_allowed_write(p: str) -> bool:
    if _is_allowed_world_file(p):
        return True
    cf = _cmp(p)
    for prefix in ALLOWED_WRITE_PREFIXES:
        pref = _cmp(prefix)
        if cf == pref.rstrip("/") or cf.startswith(pref):
            return True
    return False


def _resolved_symlink_targets(rel_path: str) -> list[str]:
    """Chemins relatifs des cibles symlink (sous les racines dépôt), s'il y en a."""
    out: list[str] = []
    for root in _repo_roots():
        for cand in (root / rel_path, root / _bare(rel_path)):
            try:
                if not cand.is_symlink():
                    continue
                resolved = cand.resolve()
                root_res = root.resolve()
                try:
                    rel = resolved.relative_to(root_res).as_posix()
                except ValueError:
                    continue
                if rel and rel not in out:
                    out.append(rel)
            except OSError:
                continue
    return out


def is_forbidden_path(rel_path: str) -> bool:
    """True si hors allowlist, invalide, ou touche une zone protégée."""
    p = _norm(rel_path)
    if not p:
        return True

    bare = _bare(p)
    if bare.startswith("world/") or bare.startswith("World/"):
        name = Path(bare).name
        if name.casefold() in {b.casefold() for b in FORBIDDEN_WORLD_BASENAMES}:
            return True

    if not _under_allowed_write(p):
        return True

    # Symlink : résoudre puis recontrôler la cible
    for target in _resolved_symlink_targets(p):
        # Évite la récursion infinie sur lien vers soi
        if _cmp(target) == _cmp(p) or _cmp(target) == _cmp(_bare(p)):
            continue
        if is_forbidden_path(target):
            return True

    # Fichier world allowlisté : pas de passage par les globs world/**
    if _is_allowed_world_file(p):
        return False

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
        cname = Path(cand).name
        for pattern in PROTECTED_PATH_GLOBS:
            pat = pattern.replace("\\", "/")
            if fnmatch.fnmatch(cand, pat) or fnmatch.fnmatch(cname, pat):
                return True
            if fnmatch.fnmatch(cand_cf, _cmp(pat)) or fnmatch.fnmatch(_cmp(cname), _cmp(pat)):
                return True
            if fnmatch.fnmatch("/" + cand, "/" + pat.lstrip("./")):
                return True
    return False


def diff_has_forbidden_ops(patch_text: str) -> list[str]:
    """Raisons de refus liées au format de diff (copy, modes, binaire)."""
    text = patch_text or ""
    reasons: list[str] = []
    if _DIFF_BINARY_RE.search(text):
        reasons.append("binary_patch")
    if _DIFF_COPY_FROM_RE.search(text) or _DIFF_COPY_TO_RE.search(text):
        reasons.append("copy_forbidden")
    bad_modes: list[str] = []
    for m in _DIFF_ANY_MODE_RE.finditer(text):
        mode = m.group(1)
        if mode != _ALLOWED_FILE_MODE and mode not in bad_modes:
            bad_modes.append(mode)
    for mode in bad_modes:
        reasons.append(f"forbidden_mode_{mode}")
    return reasons


def assert_patch_allowed(paths: Iterable[str], *, patch_text: str = "") -> dict:
    """Refuse avant HITL si un chemin est protégé / hors allowlist / invalide.

    Si ``patch_text`` est fourni : refuse aussi copy, binaires, modes sensibles.
    """
    blocked: list[str] = []
    normalized: list[str] = []

    if patch_text:
        for reason in diff_has_forbidden_ops(patch_text):
            blocked.append(reason)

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
    """Chemins touchés : +++/---, renames, copy from/to, headers git, modes."""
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

    return found
