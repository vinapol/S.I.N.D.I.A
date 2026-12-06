"""Opérations git locales uniquement — via backend.exec (jamais host git si podman)."""

from __future__ import annotations

import re
import time
from typing import Any

from ide.backend_base import ExecBackend
from ide.types import error_result

_FORBIDDEN = frozenset(
    {
        "push",
        "fetch",
        "pull",
        "clone",
        "remote",
        "ls-remote",
        "submodule",
        "request-pull",
    }
)

_ALLOWED_OPS = frozenset({"init", "status", "diff", "commit", "log", "branch"})


def git_op(
    backend: ExecBackend,
    slug: str,
    op: str,
    *,
    args: list[str] | None = None,
    message: str | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Exécute une opération git locale autorisée.

    ``op`` ∈ {init, status, diff, commit, log, branch}.
    Interdit : remote add / push / fetch / pull (et variantes).
    """
    t0 = time.monotonic()
    try:
        name = (op or "").strip().lower()
        extra = [str(a) for a in (args or [])]

        # Refuse toute tentative de commande réseau / remote dans op ou args
        blocked = _find_forbidden([name, *extra])
        if blocked:
            return error_result(
                f"opération git interdite: {blocked} (local only)",
                duration_ms=_ms(t0),
                forbidden=blocked,
            )

        if name not in _ALLOWED_OPS:
            return error_result(
                f"opération git inconnue ou interdite: {op!r}",
                duration_ms=_ms(t0),
            )

        argv = _build_argv(name, extra=extra, message=message)
        if argv is None:
            return error_result(
                "arguments git invalides",
                duration_ms=_ms(t0),
            )

        # Double-check final argv
        blocked2 = _find_forbidden(argv[1:])  # skip "git"
        if blocked2:
            return error_result(
                f"opération git interdite: {blocked2} (local only)",
                duration_ms=_ms(t0),
                forbidden=blocked2,
            )

        result = backend.exec(slug, argv, cwd=".", timeout_s=timeout_s)
        if isinstance(result, dict):
            result = dict(result)
            result.setdefault("git_op", name)
            result.setdefault("argv", argv)
        return result
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _build_argv(op: str, *, extra: list[str], message: str | None) -> list[str] | None:
    if op == "init":
        return ["git", "init", *extra]
    if op == "status":
        return ["git", "status", "--porcelain=v1", *extra] if not extra else ["git", "status", *extra]
    if op == "diff":
        return ["git", "diff", *extra]
    if op == "commit":
        msg = message if message is not None else _extract_message(extra)
        rest = [a for a in extra if a not in ("-m", msg)]
        # Retire -m <msg> déjà dans extra si on a message=
        cleaned: list[str] = []
        skip_next = False
        for a in rest:
            if skip_next:
                skip_next = False
                continue
            if a == "-m":
                skip_next = True
                continue
            cleaned.append(a)
        if not msg:
            return None
        # stage all tracked+untracked lightly: git add -A then commit
        # On laisse l'appelant gérer add ; ici commit seul.
        return ["git", "commit", "-m", msg, *cleaned]
    if op == "log":
        return ["git", "log", "--oneline", "-n", "20", *extra] if not extra else ["git", "log", *extra]
    if op == "branch":
        return ["git", "branch", *extra] if extra else ["git", "branch", "--show-current"]
    return None


def _extract_message(extra: list[str]) -> str | None:
    for i, a in enumerate(extra):
        if a == "-m" and i + 1 < len(extra):
            return extra[i + 1]
    return None


def _find_forbidden(tokens: list[str]) -> str | None:
    """Détecte remote/push/fetch/pull même sous forme ``remote add``."""
    joined = " ".join(tokens).lower()
    # remote add / set-url etc.
    if re.search(r"\bremote\b", joined):
        return "remote"
    for tok in tokens:
        t = tok.strip().lower().lstrip("-")
        # ignore flags like --pull (rare) — check exact forbidden verbs
        base = tok.strip().lower()
        if base in _FORBIDDEN:
            return base
        # git push origin, etc.
        if base.split("=")[0] in _FORBIDDEN:
            return base.split("=")[0]
    return None


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
