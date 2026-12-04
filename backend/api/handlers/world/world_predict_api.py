"""Handler `POST /world/predict`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_predict_api(user_id: str = DEFAULT_USER_ID, horizon_s: int = 300):
    """P6 — prédire s_t+Δ (opt-in WORLD_PREDICT_ACTIVE)."""
    from world.predict import predict_state

    return predict_state(user_id=user_id, horizon_s=horizon_s)
