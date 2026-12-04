"""Handler `GET /sessions`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def sessions_list(
    user_id: str = DEFAULT_USER_ID,
    project_id: str | None = None,
    scope: str = "base",
):
    """scope=base → hors projet ; scope=project&project_id=… ; scope=all → tout."""
    if project_id:
        scope = "project"
    return list_conversations(
        user_id=user_id, project_id=project_id, scope=scope
    )
