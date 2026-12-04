"""Handler `POST /assist/mail/threads/{thread_id}/close`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_close(thread_id: str, user_id: str = DEFAULT_USER_ID):
    from memory.mail_threads import close_thread

    return close_thread(user_id, thread_id)
