"""Handler `GET /assist/mail/triage/brief`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_brief(user_id: str = DEFAULT_USER_ID):
    from session.mail_triage import brief

    return {"ok": True, **brief(user_id)}
