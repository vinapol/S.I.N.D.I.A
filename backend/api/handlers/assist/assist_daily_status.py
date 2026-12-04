"""Handler `GET /assist/daily/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_daily_status(user_id: str = DEFAULT_USER_ID):
    """État du pack d'objectifs quotidiens (business + self-improve + veille)."""
    from world.daily_objectives import status as daily_status

    return daily_status(user_id)
