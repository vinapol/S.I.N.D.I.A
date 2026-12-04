"""Handler `POST /memory/consolidation/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def consolidation_step_api(user_id: str = DEFAULT_USER_ID):
    return consolidation_engine.step(user_id=user_id)
