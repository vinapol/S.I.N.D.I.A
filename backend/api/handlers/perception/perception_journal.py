"""Handler `GET /perception`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403



def perception_journal(user_id: str = DEFAULT_USER_ID, limit: int = 50):
    """Journal « activité récente » : mesures, anomalies, jobs."""
    return perception_engine.journal(user_id=user_id, limit=limit)
