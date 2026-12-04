"""Handler `DELETE /perception/{job_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_job_delete(job_id: str, user_id: str = DEFAULT_USER_ID):
    return perception_engine.delete_job(user_id=user_id, job_id=job_id)
