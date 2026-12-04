"""Handlers d'erreurs HTTP."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

async def unhandled_exception(request: Request, exc: Exception):
    """Jamais de crash worker nu : réponse JSON + log."""
    if isinstance(exc, StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"ok": False, "detail": exc.detail},
        )
    print(f"[error] {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": "internal_error",
            "detail": str(exc)[:300],
            "path": request.url.path,
        },
    )
