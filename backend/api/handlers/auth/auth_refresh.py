"""Handler `POST /auth/refresh` — prolonge la session (nouveau jti).

Plafond absolu : ``orig_iat + AUTH_TOKEN_ABSOLUTE_TTL_S`` (pas de session
glissante infinie).
"""
from __future__ import annotations

from fastapi import HTTPException, Request, Response

from api._deps import *  # noqa: F403


def auth_refresh(request: Request, response: Response):
    from auth.config import (
        AUTH_ENABLED,
        COOKIE_NAME,
        COOKIE_SAMESITE,
        COOKIE_SECURE,
        TOKEN_ABSOLUTE_TTL_S,
        TOKEN_TTL_S,
        expose_bearer_token,
    )
    from auth.middleware import extract_token, resolve_user
    from auth.revoke import RevokeStoreError, revoke_jti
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

    orig_iat = payload.get("orig_iat")
    if orig_iat is None:
        raise HTTPException(status_code=401, detail="jeton legacy — reconnecte-toi")

    # Révoque l'ancien jti (rotation)
    raw = extract_token(request)
    if raw and payload.get("jti") and payload.get("exp"):
        try:
            revoke_jti(str(payload["jti"]), float(payload["exp"]))
        except RevokeStoreError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc) or "révocation indisponible",
            ) from exc

    try:
        token = issue_token(
            payload["user_id"],
            token_version=int(user.get("token_version") or 0),
            orig_iat=int(orig_iat),
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
        max_age=TOKEN_TTL_S,
        path="/",
    )
    remaining = max(0, int(orig_iat) + int(TOKEN_ABSOLUTE_TTL_S) - int(__import__("time").time()))
    out = {
        "ok": True,
        "user_id": payload["user_id"],
        "expires_in": min(TOKEN_TTL_S, remaining),
        "absolute_remaining": remaining,
    }
    if expose_bearer_token(request.headers.get("origin")):
        out["token"] = token
    return out
