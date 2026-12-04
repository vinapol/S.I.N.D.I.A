"""Handler `GET /assist/mail/triage`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_list(user_id: str = DEFAULT_USER_ID, limit: int = 200):
    from session.mail_triage import list_pending

    try:
        return list_pending(user_id, limit=limit)
    except Exception as e:
        return {"ok": False, "data": [], "count": 0, "error": str(e)}
