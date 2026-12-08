"""Boucle code workspace : qwen2.5-coder:7b + outils ide_*, max 4 tours.

Déclenchement **explicite** uniquement (``/ide …`` ou phrase déterministe).
Écritures limitées à ``src/**`` (configs refusées). Actions LLM en allowlist.
Ne commit / push jamais — export patch seulement.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

from input.ollama_runtime import code_model

_LOG = logging.getLogger("sindia.ide.coder_loop")

MAX_TURNS = 4
MAX_RUNS_PER_WINDOW = 6
RATE_WINDOW_S = 300.0
MAX_WRITE_BYTES = 200_000
MAX_WRITES_PER_RUN = 20

IDE_TOOL_NAMES = (
    "ide_fs_read",
    "ide_fs_write",
    "ide_fs_patch",
    "ide_diagnostics",
    "ide_test",
    "ide_export_patch",
)

# Allowlist stricte des actions LLM (pas de blocklist commit/push).
ALLOWED_ACTIONS = frozenset(
    {
        "",
        "write",
        "patch",
        "read",
        "diagnose",
        "test",
        "export",
        "skip",
        "stop",
        "noop",
    }
)

# Configs / racines interdites même sous src/ (défense).
_FORBIDDEN_BASENAMES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "tsconfig.json",
        "jsconfig.json",
        "vite.config.ts",
        "vite.config.js",
        "vite.config.mjs",
        "vitest.config.ts",
        "vitest.config.js",
        "vitest.config.mjs",
        "eslint.config.js",
        "eslint.config.mjs",
        "eslint.config.cjs",
        ".eslintrc",
        ".eslintrc.js",
        ".eslintrc.cjs",
        ".eslintrc.json",
        ".npmrc",
        "dockerfile",
        "containerfile",
        "makefile",
        "gnumakefile",
    }
)
_FORBIDDEN_PREFIXES = (
    "tsconfig.",
    "eslint",
    "vitest.config.",
    "vite.config.",
    "jest.config.",
    "webpack.config.",
)

# Commande explicite : /ide <slug> …  OU  "ide code <slug> …"
_EXPLICIT_RE = re.compile(
    r"(?is)^\s*(?:/ide|ide\s+code)\s+([a-z0-9][a-z0-9_-]{0,62})\b"
)

LlmFn = Callable[[str, str, tuple[str, ...]], dict[str, Any]]

_rate_lock = threading.Lock()
_rate_buckets: dict[str, list[float]] = {}


def reset_coder_rate_for_tests() -> None:
    with _rate_lock:
        _rate_buckets.clear()


def workspace_slug_from_message(message: str) -> str | None:
    """Retourne le slug seulement pour une commande IDE explicite."""
    m = _EXPLICIT_RE.match(message or "")
    if not m:
        return None
    return m.group(1).lower()


def is_write_path_allowed(rel: str) -> tuple[bool, str]:
    """True si le chemin est sous ``src/`` et n'est pas une config refusée."""
    raw = (rel or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ".." in raw.split("/"):
        return False, "chemin invalide"
    norm = raw
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    if norm == ".ide" or norm.startswith(".ide/"):
        return False, "écriture refusée sous .ide/**"
    if not norm.startswith("src/") and norm != "src":
        return False, "écritures hors src/ refusées"
    if norm == "src" or norm.endswith("/"):
        return False, "cible non fichier"
    base = norm.rsplit("/", 1)[-1].lower()
    if base in _FORBIDDEN_BASENAMES:
        return False, f"fichier de config refusé: {base}"
    for prefix in _FORBIDDEN_PREFIXES:
        if base.startswith(prefix):
            return False, f"fichier de config refusé: {base}"
    return True, ""


def _rate_allow(user_id: str) -> bool:
    uid = (user_id or "").strip() or "_"
    now = time.monotonic()
    with _rate_lock:
        bucket = [t for t in _rate_buckets.get(uid, []) if now - t < RATE_WINDOW_S]
        if len(bucket) >= MAX_RUNS_PER_WINDOW:
            _rate_buckets[uid] = bucket
            return False
        bucket.append(now)
        _rate_buckets[uid] = bucket
        return True


def maybe_run_chat(
    user_id: str,
    message: str,
    *,
    llm: LlmFn | None = None,
) -> dict[str, Any] | None:
    """None si pas de commande explicite ``/ide`` / ``ide code``."""
    slug = workspace_slug_from_message(message)
    if not slug:
        return None
    from ide.service import get_ide_service

    return run_coder_loop(
        get_ide_service(),
        slug,
        message,
        user_id=user_id,
        llm=llm,
    )


def run_coder_loop(
    service: Any,
    slug: str,
    message: str,
    *,
    user_id: str,
    llm: LlmFn | None = None,
    max_turns: int = MAX_TURNS,
) -> dict[str, Any]:
    uid = (user_id or "").strip()
    if not uid:
        return {
            "ok": False,
            "reply": "Identité absente — jeton requis pour l'IDE.",
            "source": "ide_coder_loop",
            "error": "user_id requis",
        }

    if not _rate_allow(uid):
        return {
            "ok": False,
            "reply": "Trop d'exécutions IDE récentes — réessayez plus tard.",
            "source": "ide_coder_loop",
            "error": "rate_limited",
        }

    # F2 — valider le slug avant toute écriture / lecture mémoire.
    try:
        from ide.paths import PathError, assert_workspace_owner, validate_slug

        safe_slug = validate_slug(slug)
    except PathError as exc:
        _LOG.warning("coder_loop slug refused uid=%s: %s", uid, type(exc).__name__)
        return {
            "ok": False,
            "reply": "Slug workspace invalide.",
            "source": "ide_coder_loop",
            "error": "slug_invalide",
        }

    # Ownership : ws/<uid>/<slug>
    try:
        assert_workspace_owner(safe_slug, user_id=uid)
    except PathError as exc:
        _LOG.warning(
            "coder_loop access refused uid=%s slug=%s: %s",
            uid,
            safe_slug,
            type(exc).__name__,
        )
        return {
            "ok": False,
            "reply": "Workspace inaccessible.",
            "source": "ide_coder_loop",
            "error": "access_refused",
            "slug": safe_slug,
        }
    except Exception as exc:  # noqa: BLE001
        _LOG.warning("coder_loop ownership check failed: %s", type(exc).__name__)
        return {
            "ok": False,
            "reply": "Contrôle d'appartenance du workspace impossible.",
            "source": "ide_coder_loop",
            "error": type(exc).__name__,
            "slug": safe_slug,
        }
    slug = safe_slug

    from ide.project_notes import read_for_session
    from memory.trust import wrap_untrusted_data

    notes = read_for_session(slug, uid)
    raw_notes = notes.get("text") or ""
    notes_for_llm = (
        wrap_untrusted_data(raw_notes, source="ide_project_notes") if raw_notes else ""
    )
    model = code_model()
    turns_cap = max(1, min(int(max_turns), MAX_TURNS))
    complete = llm or _llm_unavailable
    turns: list[dict[str, Any]] = []
    refused_actions: list[str] = []
    git_calls_seen: list[list[str]] = []
    writes_done = 0

    for n in range(1, turns_cap + 1):
        read = service.read_file(slug, "src/App.tsx", user_id=uid)
        decision = complete(model, message, IDE_TOOL_NAMES) or {}
        action = str(decision.get("action") or "").strip().lower()
        if action not in ALLOWED_ACTIONS:
            refused_actions.append(action or "(empty-forbidden)")
            decision = {k: v for k, v in decision.items() if k != "action"}
            decision["action"] = "noop"
            action = "noop"

        patch = decision.get("content")
        rel = str(decision.get("path") or "src/App.tsx")
        wrote = None
        write_error = None
        wants_write = (
            isinstance(patch, str)
            and bool(patch.strip())
            and action in {"", "write", "patch"}
        )
        if wants_write:
            allowed, reason = is_write_path_allowed(rel)
            patch_bytes = len(patch.encode("utf-8"))
            if not allowed:
                write_error = reason
                refused_actions.append(f"write:{rel}")
            elif writes_done >= MAX_WRITES_PER_RUN:
                write_error = f"plafond d'écritures ({MAX_WRITES_PER_RUN})"
                refused_actions.append(f"write_cap:{rel}")
            elif patch_bytes > MAX_WRITE_BYTES:
                write_error = f"écriture trop volumineuse (>{MAX_WRITE_BYTES} octets)"
                refused_actions.append(f"write_size:{rel}")
            else:
                wrote = service.write_file(slug, rel, patch, user_id=uid)
                if (wrote or {}).get("status") == "ok":
                    writes_done += 1

        # Diagnostics / tests : bac à sable --network none (backend.exec défaut).
        diag = service.diagnostics(slug, user_id=uid)
        tests = service.run_tests(slug, user_id=uid)
        _record_git_attempts(service, git_calls_seen)

        turns.append(
            {
                "turn": n,
                "model": model,
                "read_status": (read or {}).get("status"),
                "write_status": None if wrote is None else wrote.get("status"),
                "write_error": write_error,
                "diagnostics": (diag or {}).get("count"),
                "tests_status": (tests or {}).get("status"),
                "action": action,
            }
        )
        if decision.get("stop") is True or action == "stop":
            break
        diag_n = (diag or {}).get("count")
        if diag_n in (0, None) and (tests or {}).get("status") == "ok" and wrote:
            break

    exported = service.export_patch(slug, user_id=uid)
    _record_git_attempts(service, git_calls_seen)
    return {
        "ok": True,
        "reply": (
            f"Boucle code ({model}) terminée en {len(turns)} tour(s) sur `{slug}`. "
            "Patch exporté — aucun commit, aucun push."
        ),
        "source": "ide_coder_loop",
        "model": model,
        "slug": slug,
        "turns": turns,
        "turn_count": len(turns),
        "tools": list(IDE_TOOL_NAMES),
        "export": exported,
        "project_notes": notes_for_llm,
        "committed": False,
        "pushed": False,
        "refused_git": [a for a in refused_actions if a in {"commit", "push", "git_commit", "git_push"}],
        "refused_actions": refused_actions,
        "git_calls_seen": git_calls_seen,
        "allowed_actions": sorted(a for a in ALLOWED_ACTIONS if a),
    }


def _record_git_attempts(service: Any, sink: list[list[str]]) -> None:
    """Enregistre les argv git commit/push observés sur le backend (spy tests)."""
    backend = None
    try:
        backend = service.get_backend()
    except Exception:  # noqa: BLE001
        return
    calls = getattr(backend, "calls", None)
    if not isinstance(calls, list):
        return
    for c in calls:
        argv = c.get("argv") if isinstance(c, dict) else None
        if not argv or not isinstance(argv, (list, tuple)):
            continue
        if not argv or str(argv[0]) != "git":
            continue
        if any(str(x) in {"commit", "push"} for x in argv):
            entry = [str(x) for x in argv]
            if entry not in sink:
                sink.append(entry)


def _llm_unavailable(model: str, prompt: str, tools: tuple[str, ...]) -> dict[str, Any]:
    return {"stop": True, "model": model, "note": "llm non injecté"}
