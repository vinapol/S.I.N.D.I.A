"""Handler `GET /perception/vision/scene`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_vision_scene(user_id: str = DEFAULT_USER_ID, query: str = ""):
    """MVP-2.4 : inventaire scène depuis graphe/tracks (pas de VLM)."""
    from perception import vision as vision_mod

    return vision_mod.scene_inventory(user_id, query=query or None)
