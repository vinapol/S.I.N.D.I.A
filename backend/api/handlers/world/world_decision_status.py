"""Handler `GET /world/decision/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_decision_status(user_id: str = DEFAULT_USER_ID):
    from world.decision import decide_status

    return decide_status(user_id)
