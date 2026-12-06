"""Exécution argv dans le sandbox (délègue au backend)."""

from __future__ import annotations

import time
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.types import error_result


def exec_argv(
    backend: ExecBackend,
    slug: str,
    argv: list[str],
    *,
    cwd: str = ".",
    stdin: str | None = None,
    timeout_s: float | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        if backend is None:
            return error_result("backend absent", duration_ms=_ms(t0))
        timeout = (
            float(timeout_s)
            if timeout_s is not None
            else float(config.IDE_EXEC_TIMEOUT_S)
        )
        return backend.exec(
            slug,
            list(argv),
            cwd=cwd or ".",
            stdin=stdin,
            timeout_s=timeout,
            env=env,
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
