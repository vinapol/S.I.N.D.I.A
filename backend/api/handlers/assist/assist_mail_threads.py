"""Handler `GET /assist/mail/threads`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_threads(user_id: str = DEFAULT_USER_ID, statut: str | None = None, limit: int = 30):
    from memory.mail_threads import list_threads

    return list_threads(user_id, statut=statut, limit=limit)
