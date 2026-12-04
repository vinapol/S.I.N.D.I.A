"""Handler `POST /assist/code/discard`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_discard(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import discard_pending

    return discard_pending(user_id)
