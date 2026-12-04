"""Handler `POST /world/phys/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_step_api(body: PhysStepBody):
    from world.phys_state import step_user

    return step_user(
        body.user_id, n=body.n, dt=body.dt, symbolize=body.symbolize
    )
