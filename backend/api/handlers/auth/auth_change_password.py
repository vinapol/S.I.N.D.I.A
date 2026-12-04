"""Handler `POST /auth/password`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def auth_change_password(body: AuthPasswordBody, request: Request):
    from auth.config import AUTH_ENABLED
    from auth.middleware import resolve_user
    from auth.users import change_password

    if not AUTH_ENABLED:
        return {"ok": False, "error": "auth désactivée"}
    payload = resolve_user(request)
    if not payload:
        raise HTTPException(status_code=401, detail="non authentifié")
    res = change_password(payload["user_id"], body.old_password, body.new_password)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "échec")
    return res
