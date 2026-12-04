"""Handler `GET /perception/vision/priors`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_priors(
    user_id: str = DEFAULT_USER_ID,
    contexte: str = "bureau",
    limit: int = 24,
):
    """MVP-2.3 : candidats de scène pour borner la vision device."""
    from perception import vision as vision_mod

    return vision_mod.scene_priors(user_id, contexte=contexte, limit=limit)
