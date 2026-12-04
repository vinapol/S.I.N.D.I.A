"""Handler `GET /assist/briefing/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_briefing_status(user_id: str = DEFAULT_USER_ID):
    """Dernier briefing proactif (toast / TTS / pending chat)."""
    from world.briefing import status as briefing_status

    return briefing_status(user_id)
