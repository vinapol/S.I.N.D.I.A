"""Handler `GET /perception/vision/tracks`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_tracks(user_id: str = DEFAULT_USER_ID, active_only: bool = True):
    from perception import vision as vision_mod

    return vision_mod.list_tracks(user_id, active_only=active_only)
