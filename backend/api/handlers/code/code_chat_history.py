"""Handler `GET /code/chat/history`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def code_chat_history(
    user_id: str = DEFAULT_USER_ID,
    session_id: str = "default",
    limit: int = 200,
):
    from session.code_chat import list_turns

    return list_turns(user_id, session_id, limit=limit)
