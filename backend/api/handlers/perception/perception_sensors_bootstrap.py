"""Handler `POST /perception/sensors/bootstrap`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def perception_sensors_bootstrap(body: PerceptionBootstrap | None = None):
    """Phase 11 : active les capteurs logiciels (+ mail_inbox / slack)."""
    body = body or PerceptionBootstrap()
    return perception_engine.bootstrap_software_sensors(
        user_id=body.user_id,
        intervalle_s=body.intervalle_s,
        include_meteo=body.include_meteo,
    )
