"""Handler `POST /perception/vision/commit`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def perception_vision_commit(body: VisionCommitBody):
    """Enregistrer les détections YOLO(+DeepSORT) dans le graphe."""
    from perception import vision as vision_mod

    return vision_mod.commit_observation(body.user_id, obs_id=body.obs_id)
