"""Forme de résultat IDE — jamais d'exception vers l'appelant public."""

from __future__ import annotations

from typing import Any


def make_result(
    *,
    status: str = "ok",
    exit_code: int | None = 0,
    stdout: str = "",
    stderr: str = "",
    duration_ms: int = 0,
    files_changed: list[str] | None = None,
    quota: dict[str, Any] | None = None,
    error: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Construit le dict standard `{status, exit_code, stdout, …}`."""
    out: dict[str, Any] = {
        "status": status,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "duration_ms": int(duration_ms),
        "files_changed": list(files_changed or []),
        "quota": dict(quota or {}),
    }
    if error is not None:
        out["error"] = error
    for key, value in extra.items():
        if key not in out:
            out[key] = value
    return out


def error_result(
    message: str,
    *,
    exit_code: int | None = None,
    duration_ms: int = 0,
    quota: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return make_result(
        status="error",
        exit_code=exit_code,
        duration_ms=duration_ms,
        quota=quota,
        error=str(message),
        **extra,
    )
