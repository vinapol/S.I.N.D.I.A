"""Handler `GET /auth/me`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def auth_me(request: Request):
    from auth.config import AUTH_ENABLED
    from auth.middleware import resolve_user
    from auth.users import get_user

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True, "user_id": DEFAULT_USER_ID}
    payload = resolve_user(request)
    if not payload:
        raise HTTPException(status_code=401, detail="non authentifié")
    user = get_user(payload["user_id"])
    return {
        "ok": True,
        "user_id": payload["user_id"],
        "display_name": (user or {}).get("display_name") or payload["user_id"],
    }
