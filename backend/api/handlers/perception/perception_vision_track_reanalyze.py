"""Handler `GET /perception/vision/track/{track_id}/reanalyze`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_track_reanalyze(
    track_id: str,
    user_id: str = DEFAULT_USER_ID,
):
    """MVP-2.2/2.4 : le device doit-il reclasser ce track ?"""
    from perception import vision as vision_mod

    return vision_mod.track_needs_reanalyze(user_id, track_id)
