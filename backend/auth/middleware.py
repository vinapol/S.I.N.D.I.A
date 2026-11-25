"""Middleware HTTP — exige un jeton sauf routes publiques."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from auth.config import (
    AUTH_ENABLED,
    COOKIE_NAME,
    PUBLIC_EXACT,
    PUBLIC_PREFIXES,
)
from auth.tokens import verify_token


def _is_public(path: str) -> bool:
    if path in PUBLIC_EXACT:
        return True
    for pref in PUBLIC_PREFIXES:
        if path == pref or path.startswith(pref + "/"):
            return True
    return False


def extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return request.cookies.get(COOKIE_NAME)


def resolve_user(request: Request) -> dict | None:
    token = extract_token(request)
    if not token:
        return None
    return verify_token(token)


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if not AUTH_ENABLED:
            request.state.user_id = None
            request.state.auth_optional = True
            return await call_next(request)

        path = request.url.path
        if request.method == "OPTIONS" or _is_public(path):
            return await call_next(request)

        user = resolve_user(request)
        if not user:
            return JSONResponse(
                {"ok": False, "error": "non authentifié", "auth_required": True},
                status_code=401,
            )
        request.state.user_id = user["user_id"]
        request.state.auth_optional = False
        return await call_next(request)
