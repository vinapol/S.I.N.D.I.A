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


# En-tête non simple : un formulaire cross-site ne peut pas le poser.
# Le fetch du desktop l'envoie. Un Bearer valide (mobile) en est dispensé.
CSRF_HEADER = "x-sindia-request"
CSRF_VALUE = "1"
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def extract_token(request: Request) -> str | None:
    return bearer_token(request) or request.cookies.get(COOKIE_NAME)


def cookie_csrf_failure(request: Request) -> JSONResponse | None:
    """403 si une requête qui change l'état s'authentifie seulement par cookie.

    Le Bearer (Expo) n'est pas concerné. Un Bearer invalide ne sert pas à
    contourner le contrôle pendant que le cookie de session est présent.
    """
    if not AUTH_ENABLED:
        return None
    if request.method not in _UNSAFE_METHODS:
        return None
    if _is_public(request.url.path):
        return None
    raw_bearer = bearer_token(request)
    if raw_bearer and verify_token(raw_bearer):
        return None
    if not request.cookies.get(COOKIE_NAME):
        return None
    sent = (request.headers.get(CSRF_HEADER) or "").strip()
    if sent == CSRF_VALUE:
        return None
    return JSONResponse(
        {"ok": False, "error": "csrf", "auth_required": True},
        status_code=403,
    )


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

        blocked = cookie_csrf_failure(request)
        if blocked is not None:
            return blocked

        user = resolve_user(request)
        if not user:
            return JSONResponse(
                {"ok": False, "error": "non authentifié", "auth_required": True},
                status_code=401,
            )
        request.state.user_id = user["user_id"]
        request.state.auth_optional = False
        return await call_next(request)
