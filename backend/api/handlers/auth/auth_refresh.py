"""Handler `POST /auth/refresh` — prolonge la session (nouveau jti)."""
from __future__ import annotations

from fastapi import HTTPException, Request, Response

from api._deps import *  # noqa: F403


def auth_refresh(request: Request, response: Response):
    from auth.config import (
        AUTH_ENABLED,
        COOKIE_NAME,
        COOKIE_SAMESITE,
        COOKIE_SECURE,
        TOKEN_TTL_S,
        expose_bearer_token,
    )
    from auth.middleware import extract_token, resolve_user
    from auth.revoke import revoke_jti
    from auth.tokens import issue_token
    from auth.users import get_user

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True}

    payload = resolve_user(request)
    if not payload:
        raise HTTPException(status_code=401, detail="non authentifié")

    user = get_user(payload["user_id"])
    if not user or not user.get("active"):
        raise HTTPException(status_code=401, detail="compte inactif")

    # Révoque l'ancien jti (rotation)
    raw = extract_token(request)
    if raw:
        old = payload
        if old.get("jti") and old.get("exp"):
            revoke_jti(str(old["jti"]), float(old["exp"]))

    token = issue_token(
        payload["user_id"],
        token_version=int(user.get("token_version") or 0),
    )
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
        max_age=TOKEN_TTL_S,
        path="/",
    )
    out = {
        "ok": True,
        "user_id": payload["user_id"],
        "expires_in": TOKEN_TTL_S,
    }
    if expose_bearer_token(request.headers.get("origin")):
        out["token"] = token
    return out
