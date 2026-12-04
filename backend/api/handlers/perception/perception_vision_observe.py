"""Handler `POST /perception/vision/observe`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

async def perception_vision_observe(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    track_id: str | None = Form(default=None),
    confiance: float | None = Form(default=None),
    analyze: bool = Form(default=False),
    propose: bool = Form(default=False),
    filename: str | None = Form(default=None),
):
    """Upload caméra → observation. analyze=Live YOLO(+DeepSORT) ; propose=graphe."""
    from perception import vision as vision_mod

    raw = await file.read()
    # Expo uploadAsync envoie souvent un nom générique sur la part fichier ;
    # le champ Form `filename` (hint mobile) a priorité pour le stub / logs.
    fname = (filename or file.filename or "capture.jpg").strip() or "capture.jpg"
    out = vision_mod.observe(
        user_id,
        raw,
        filename=fname,
        mime=file.content_type,
        confiance=confiance,
        track_id=track_id or None,
    )
    if out.get("ok") and analyze:
        out["analysis"] = vision_mod.analyze_image(
            user_id,
            obs_id=out.get("obs_id"),
            filename=fname,
            propose=bool(propose),
            session_key=track_id or None,
        )
    return out
