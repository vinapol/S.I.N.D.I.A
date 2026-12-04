"""Handler `POST /world/phys/predict`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_predict_api(body: PhysPredictBody):
    from world.phys_predict import predict_phys

    return predict_phys(body.user_id, n=body.n, dt=body.dt)
