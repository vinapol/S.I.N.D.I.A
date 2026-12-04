"""Handler `GET /world/phys/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_status_api(user_id: str = DEFAULT_USER_ID):
    from world.phys_predict import phys_status

    return phys_status(user_id)
