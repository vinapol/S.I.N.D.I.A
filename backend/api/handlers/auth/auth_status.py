"""Handler `GET /auth/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403



def auth_status():
    from auth.config import AUTH_ENABLED, BOOTSTRAP_USER
    from auth.users import count_users

    n = 0
    try:
        n = count_users()
    except Exception:
        n = -1
    return {
        "ok": True,
        "enabled": AUTH_ENABLED,
        "users": n,
        "bootstrap_user": BOOTSTRAP_USER if n == 0 else None,
        "needs_bootstrap": AUTH_ENABLED and n == 0,
    }
