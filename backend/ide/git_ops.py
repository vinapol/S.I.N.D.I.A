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

# Flags git supplémentaires autorisés (F3) — pas de hooks / textconv / ext-diff.
_ALLOWED_FLAGS = frozenset(
    {
        "--porcelain=v1",
        "--porcelain",
        "--oneline",
        "--stat",
        "--name-only",
        "--name-status",
        "--cached",
        "--staged",
        "--no-ext-diff",
        "--no-textconv",
        "--show-current",
        "-n",
        "-q",
        "--short",
    }
)

# Préfixe argv commun : coupe hooks et filtres externes (F3).
_GIT_SAFE_PREFIX = [
    "git",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "diff.external=",
    "--no-pager",
]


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
        if not _backend_is_sandbox(backend):
            return error_result(
                "git IDE réservé au bac à sable (podman/bwrap)",
                duration_ms=_ms(t0),
                code="ide_sandbox_required",
            )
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

        bad_extra = _validate_extra(extra)
        if bad_extra:
            return error_result(
                f"argument git refusé: {bad_extra!r}",
                duration_ms=_ms(t0),
                code="git_arg_forbidden",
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


def _backend_is_sandbox(backend: ExecBackend) -> bool:
    name = getattr(backend, "name", "") or ""
    return name in {"podman", "bwrap", "fake"}


def _validate_extra(extra: list[str]) -> str | None:
    """Refuse flags hors liste blanche et chemins suspects."""
    i = 0
    while i < len(extra):
        a = extra[i]
        if a.startswith("-"):
            if a in _ALLOWED_FLAGS:
                if a == "-n" and i + 1 < len(extra) and extra[i + 1].isdigit():
                    i += 2
                    continue
                i += 1
                continue
            if a.startswith("-n") and a[2:].isdigit():
                i += 1
                continue
            return a
        # chemin relatif simple
        if a.startswith("-") or ".." in a.split("/") or a.startswith("/"):
            return a
        i += 1
    return None


def _build_argv(op: str, *, extra: list[str], message: str | None) -> list[str] | None:
    prefix = list(_GIT_SAFE_PREFIX)
    if op == "init":
        return [*prefix, "init", *extra]
    if op == "status":
        if extra:
            return [*prefix, "status", *extra]
        return [*prefix, "status", "--porcelain=v1"]
    if op == "diff":
        # Coupe textconv / ext-diff même si l'appelant oublie (F3 / M8)
        flags = ["--no-ext-diff", "--no-textconv"]
        return [*prefix, "diff", *flags, *extra]
    if op == "commit":
        msg = message if message is not None else _extract_message(extra)
        rest = [a for a in extra if a not in ("-m", msg)]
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
        return [*prefix, "commit", "--no-verify", "-m", msg, *cleaned]
    if op == "log":
        if extra:
            return [*prefix, "log", *extra]
        return [*prefix, "log", "--oneline", "-n", "20"]
    if op == "branch":
        if extra:
            return [*prefix, "branch", *extra]
        return [*prefix, "branch", "--show-current"]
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
