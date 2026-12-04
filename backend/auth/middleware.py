"""Middleware HTTP — exige un jeton sauf routes publiques.

Le sujet du jeton est la seule identité effective : `user_id` fourni par le
client (query, JSON, formulaire) est écrasé avant les handlers.
"""

from __future__ import annotations

from starlette.datastructures import State
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from auth import config as auth_config
from auth.bind_user import rewrite_body, rewrite_query
from auth.tokens import verify_token

_BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _is_public(path: str) -> bool:
    if path in auth_config.PUBLIC_EXACT:
        return True
    for pref in auth_config.PUBLIC_PREFIXES:
        if path == pref or path.startswith(pref + "/"):
            return True
    return False


def extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return request.cookies.get(auth_config.COOKIE_NAME)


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


def _replay(body: bytes) -> Receive:
    sent = False

    async def receive() -> Message:
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return receive


class AuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if not auth_config.AUTH_ENABLED:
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

        if method in _BODY_METHODS:
            body = await request.body()
            content_type = _header(scope, "content-type")
            new_body = rewrite_body(body, content_type, uid)
            if new_body != body:
                _set_header(scope, "content-length", str(len(new_body)))
            receive = _replay(new_body)

        await self.app(scope, receive, send)
