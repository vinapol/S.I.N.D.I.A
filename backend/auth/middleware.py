"""Middleware HTTP — exige un jeton sauf routes publiques.

Le sujet du jeton est la seule identité effective : `user_id` fourni par le
client (query, JSON, formulaire) est écrasé avant les handlers.
Une requête qui change l'état et ne s'authentifie que par le cookie
``sindia_session`` doit en plus porter ``X-SINDIA-Request: 1``.
"""

from __future__ import annotations

import os

from starlette.datastructures import State
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from auth import config as auth_config
from auth.bind_user import (
    BodyRejected,
    reset_bound_user,
    rewrite_body,
    rewrite_query,
    set_bound_user,
)
from auth.tokens import verify_token

_BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Uploads (audio, documents) compris. Au-delà : 413, le corps n'est pas bufferisé.
MAX_BODY_BYTES = int(os.getenv("SINDIA_MAX_BODY_BYTES", str(32 * 1024 * 1024)))


def _is_public(path: str) -> bool:
    if path in auth_config.PUBLIC_EXACT:
        return True
    for pref in auth_config.PUBLIC_PREFIXES:
        if path == pref or path.startswith(pref + "/"):
            return True
    return False


# En-tête non simple : un formulaire cross-site ne peut pas le poser.
# Le fetch du desktop l'envoie. Un Bearer valide (mobile) en est dispensé.
CSRF_HEADER = "x-sindia-request"
CSRF_VALUE = "1"
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Copie au chargement. Les tests patchent soit ce nom
# (``auth.middleware.AUTH_ENABLED``), soit ``auth.config.AUTH_ENABLED``.
# Une valeur identique à la copie suit la config ; une valeur remplacée prime.
AUTH_ENABLED = auth_config.AUTH_ENABLED
_AUTH_SNAPSHOT = AUTH_ENABLED


def _auth_enabled() -> bool:
    if AUTH_ENABLED is not _AUTH_SNAPSHOT:
        return bool(AUTH_ENABLED)
    return bool(auth_config.AUTH_ENABLED)


def bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def extract_token(request: Request) -> str | None:
    return bearer_token(request) or request.cookies.get(auth_config.COOKIE_NAME)


def cookie_csrf_failure(request: Request) -> JSONResponse | None:
    """403 si une requête qui change l'état s'authentifie seulement par cookie.

    Le Bearer (Expo) n'est pas concerné. Un Bearer invalide ne sert pas à
    contourner le contrôle pendant que le cookie de session est présent.
    """
    if not _auth_enabled():
        return None
    if request.method not in _UNSAFE_METHODS:
        return None
    if _is_public(request.url.path):
        return None
    raw_bearer = bearer_token(request)
    if raw_bearer and verify_token(raw_bearer):
        return None
    if not request.cookies.get(auth_config.COOKIE_NAME):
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


def _header(scope: Scope, name: str) -> str:
    target = name.lower().encode("latin-1")
    for key, value in scope.get("headers") or []:
        if key.lower() == target:
            return value.decode("latin-1")
    return ""


def _set_header(scope: Scope, name: str, value: str) -> None:
    target = name.lower().encode("latin-1")
    headers = [
        (key, val)
        for key, val in (scope.get("headers") or [])
        if key.lower() != target
    ]
    headers.append((target, value.encode("latin-1")))
    scope["headers"] = headers


def _ensure_state(scope: Scope) -> dict:
    raw = scope.get("state")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, State):
        scope["state"] = raw._state
        return raw._state
    state: dict = {}
    scope["state"] = state
    return state


async def _read_limited(request: Request, limit: int) -> bytes | None:
    """Lit le corps jusqu'à ``limit`` octets. None si la limite est dépassée."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _replay(body: bytes, original: Receive) -> Receive:
    """Rejoue le corps, puis rend la main au canal d'origine (disconnect inclus)."""
    sent = False

    async def receive() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await original()

    return receive


class AuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if not _auth_enabled():
            state = _ensure_state(scope)
            state["user_id"] = None
            state["auth_optional"] = True
            await self.app(scope, receive, send)
            return

        path = scope.get("path") or ""
        method = scope.get("method") or "GET"
        if method == "OPTIONS" or _is_public(path):
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        blocked = cookie_csrf_failure(request)
        if blocked is not None:
            await blocked(scope, receive, send)
            return

        user = resolve_user(request)
        if not user:
            response: Response = JSONResponse(
                {"ok": False, "error": "non authentifié", "auth_required": True},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        uid = str(user["user_id"])
        state = _ensure_state(scope)
        state["user_id"] = uid
        state["auth_optional"] = False
        scope["query_string"] = rewrite_query(scope.get("query_string") or b"", uid)
        bound = set_bound_user(uid)
        try:
            if method in _BODY_METHODS:
                body = await _read_limited(request, MAX_BODY_BYTES)
                if body is None:
                    response = JSONResponse(
                        {"ok": False, "error": "corps trop volumineux"},
                        status_code=413,
                    )
                    await response(scope, receive, send)
                    return
                content_type = _header(scope, "content-type")
                try:
                    new_body, new_type = rewrite_body(body, content_type, uid)
                except BodyRejected as exc:
                    response = JSONResponse(
                        {"ok": False, "error": exc.detail},
                        status_code=exc.status_code,
                    )
                    await response(scope, receive, send)
                    return
                if new_type:
                    _set_header(scope, "content-type", new_type)
                if new_body != body or new_type:
                    _set_header(scope, "content-length", str(len(new_body)))
                receive = _replay(new_body, request.receive)

            await self.app(scope, receive, send)
        finally:
            reset_bound_user(bound)
