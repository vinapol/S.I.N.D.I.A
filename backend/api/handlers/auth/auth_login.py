"""Handler `POST /auth/login`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def auth_login(body: AuthLoginBody, response: Response):
    from auth.config import (
        AUTH_ENABLED,
        COOKIE_NAME,
        COOKIE_SAMESITE,
        COOKIE_SECURE,
        TOKEN_TTL_S,
    )
    from auth.tokens import issue_token
    from auth.users import authenticate, bootstrap_users, count_users

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True, "user_id": body.user_id}

    if count_users() == 0:
        boot = bootstrap_users()
        if not boot.get("ok"):
            raise HTTPException(status_code=503, detail=boot.get("error") or "bootstrap")

    user = authenticate(body.user_id.strip(), body.password)
    if not user:
        raise HTTPException(status_code=401, detail="identifiants invalides")
    token = issue_token(user["user_id"])
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
        max_age=TOKEN_TTL_S,
        path="/",
    )
    return {
        "ok": True,
        "user_id": user["user_id"],
        "display_name": user.get("display_name"),
        "token": token,
        "expires_in": TOKEN_TTL_S,
    }
