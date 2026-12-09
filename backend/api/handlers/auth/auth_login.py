"""Handler `POST /auth/login`."""
from __future__ import annotations

import logging

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

log = logging.getLogger("sindia.auth.login")


def auth_login(body: AuthLoginBody, request: Request, response: Response):
    from auth.config import (
        AUTH_ENABLED,
        COOKIE_NAME,
        COOKIE_SAMESITE,
        COOKIE_SECURE,
        TOKEN_TTL_S,
        expose_bearer_token,
    )
    from auth.client_ip import client_ip_from_request
    from auth.login_limit import (
        clear_login_failures,
        consume_login_attempt,
        record_combo_failure,
    )
    from auth.tokens import issue_token
    from auth.users import authenticate, bootstrap_users, count_users

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True, "user_id": body.user_id}

    client_ip = client_ip_from_request(request)
    account = (body.user_id or "").strip()
    # Consommation atomique (IP + IP|compte + backoff IP|compte) avant auth.
    # Pas de lock compte global : un tiers ne peut pas bloquer Moïse/owner.
    allowed, reason = consume_login_attempt(client_ip, account)
    if not allowed:
        log.warning(
            "login rate-limited ip=%s account=%s reason=%s",
            client_ip,
            account or "-",
            reason,
        )
        raise HTTPException(
            status_code=429,
            detail="trop de tentatives — réessaie plus tard",
        )

    if count_users() == 0:
        boot = bootstrap_users()
        if not boot.get("ok"):
            raise HTTPException(status_code=503, detail=boot.get("error") or "bootstrap")

    user = authenticate(account, body.password)
    if not user:
        record_combo_failure(client_ip, account)
        log.warning("login failed ip=%s account=%s", client_ip, account or "-")
        raise HTTPException(status_code=401, detail="identifiants invalides")
    clear_login_failures(client_ip, account)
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
    payload = {
        "ok": True,
        "user_id": user["user_id"],
        "display_name": user.get("display_name"),
        "expires_in": TOKEN_TTL_S,
    }
    if expose_bearer_token(request.headers.get("origin")):
        payload["token"] = token
    return payload
