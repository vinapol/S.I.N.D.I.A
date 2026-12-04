"""Handler `GET /world/phys/phone`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_phone_status_api(user_id: str = DEFAULT_USER_ID, limit: int = 20):
    from world.phys_phone import get_phone_status

    return get_phone_status(user_id, limit=limit)
