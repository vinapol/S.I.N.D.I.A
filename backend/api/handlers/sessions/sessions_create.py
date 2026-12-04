"""Handler `POST /sessions`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def sessions_create(body: SessionCreate):
    return create_conversation(
        user_id=body.user_id,
        title=body.title,
        project_id=body.project_id,
    )
