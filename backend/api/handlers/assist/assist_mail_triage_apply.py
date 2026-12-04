"""Handler `POST /assist/mail/triage/apply`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_apply(user_id: str = DEFAULT_USER_ID):
    """Valide le triage pending → archive pubs + label utiles."""
    from session.mail_triage import apply_pending

    return apply_pending(user_id)
