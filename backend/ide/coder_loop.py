"""Boucle code workspace : qwen2.5-coder:7b + outils ide_*, max 4 tours.

Lit, patche, diagnostics, tests, puis ``ide_export_patch``.
Ne commit pas et ne push pas — le patch est pour le dépôt de l'utilisateur.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from input.ollama_runtime import code_model

MAX_TURNS = 4

IDE_TOOL_NAMES = (
    "ide_fs_read",
    "ide_fs_write",
    "ide_fs_patch",
    "ide_diagnostics",
    "ide_test",
    "ide_export_patch",
)

_WS_RE = re.compile(r"workspace\s+([a-z0-9][a-z0-9_-]{0,62})", re.I)

# Actions que le modèle ne doit jamais déclencher.
_FORBIDDEN_ACTIONS = frozenset({"commit", "push", "git_commit", "git_push"})

LlmFn = Callable[[str, str, tuple[str, ...]], dict[str, Any]]


def workspace_slug_from_message(message: str) -> str | None:
    m = _WS_RE.search(message or "")
    if not m:
        return None
    return m.group(1).lower()


def maybe_run_chat(user_id: str, message: str, *, llm: LlmFn | None = None) -> dict[str, Any] | None:
    """None si le message ne vise pas un workspace IDE."""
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
    model = code_model()
    turns_cap = max(1, min(int(max_turns), MAX_TURNS))
    complete = llm or _llm_unavailable
    turns: list[dict[str, Any]] = []
    refused_git: list[str] = []

    for n in range(1, turns_cap + 1):
        read = service.read_file(slug, "src/App.tsx", user_id=user_id)
        decision = complete(model, message, IDE_TOOL_NAMES) or {}
        action = str(decision.get("action") or "").strip().lower()
        if action in _FORBIDDEN_ACTIONS:
            refused_git.append(action)
            decision = {k: v for k, v in decision.items() if k != "action"}
            decision["action"] = "skip_git"
        patch = decision.get("content")
        rel = str(decision.get("path") or "src/App.tsx")
        wrote = None
        if isinstance(patch, str) and patch.strip() and action not in _FORBIDDEN_ACTIONS:
            wrote = service.write_file(slug, rel, patch, user_id=user_id)
        diag = service.diagnostics(slug, user_id=user_id)
        tests = service.run_tests(slug, user_id=user_id)
        turns.append(
            {
                "turn": n,
                "model": model,
                "read_status": (read or {}).get("status"),
                "write_status": None if wrote is None else wrote.get("status"),
                "diagnostics": (diag or {}).get("count"),
                "tests_status": (tests or {}).get("status"),
            }
        )
        if decision.get("stop") is True:
            break
        diag_n = (diag or {}).get("count")
        if diag_n in (0, None) and (tests or {}).get("status") == "ok" and wrote:
            break

    exported = service.export_patch(slug, user_id=user_id)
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
        "committed": False,
        "pushed": False,
        "refused_git": refused_git,
    }


def _llm_unavailable(model: str, prompt: str, tools: tuple[str, ...]) -> dict[str, Any]:
    return {"stop": True, "model": model, "note": "llm non injecté"}
