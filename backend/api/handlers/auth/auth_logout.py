"""Handler `POST /auth/logout`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def auth_logout(response: Response):
    from auth.config import COOKIE_NAME, COOKIE_SAMESITE, COOKIE_SECURE

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
    )
    return {"ok": True}
