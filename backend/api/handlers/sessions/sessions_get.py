"""Handler `GET /sessions/{session_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def sessions_get(session_id: str):
    return get_conversation(session_id)
