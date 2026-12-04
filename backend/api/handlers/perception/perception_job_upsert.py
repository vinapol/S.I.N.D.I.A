"""Handler `POST /perception`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_job_upsert(body: PerceptionJobCreate):
    """Crée/met à jour un job capteur (intervalle, seuils déclaratifs, actif)."""
    return perception_engine.upsert_job(
        user_id=body.user_id,
        capteur=body.capteur,
        intervalle_s=body.intervalle_s,
        seuils=body.seuils,
        active=body.active,
    )
