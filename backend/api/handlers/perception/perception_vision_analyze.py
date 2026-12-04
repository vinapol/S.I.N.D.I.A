"""Handler `POST /perception/vision/analyze`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_analyze(
    user_id: str = DEFAULT_USER_ID,
    obs_id: str | None = None,
    filename: str | None = None,
    propose: bool = True,
):
    """MVP-2.1 : labels → candidates / asserts (propose=écriture graphe)."""
    from perception import vision as vision_mod

    return vision_mod.analyze_image(
        user_id, obs_id=obs_id, filename=filename, propose=propose
    )
