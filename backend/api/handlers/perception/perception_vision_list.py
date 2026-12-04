"""Handler `GET /perception/vision/observations`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_list(user_id: str = DEFAULT_USER_ID, limit: int = 30):
    from perception import vision as vision_mod

    return vision_mod.list_observations(user_id, limit=limit)
