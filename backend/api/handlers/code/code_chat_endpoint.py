"""Handler `POST /code/chat`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def code_chat_endpoint(body: CodeChatBody):
    from session.code_chat import code_chat

    return code_chat(
        user_id=body.user_id,
        session_id=body.session_id or "default",
        message=body.message,
        path=body.path,
        file_content=body.file_content,
        selection=body.selection,
    )
