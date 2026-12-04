"""Handler `POST /assist/code/apply`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_apply(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import apply_pending

    return apply_pending(user_id)
