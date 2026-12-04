"""Handler `POST /perception/vision/track`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def perception_vision_track(body: VisionTrackBody):
    """MVP-2.2 : upsert track_id ↔ objet_N."""
    from perception import vision as vision_mod

    return vision_mod.upsert_track(
        body.user_id,
        body.track_id,
        label=body.label,
        box=body.box,
        score=body.score,
        objet_id=body.objet_id,
        gone=body.gone,
    )
