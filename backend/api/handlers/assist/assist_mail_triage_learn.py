"""Handler `POST /assist/mail/triage/learn`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_learn(user_id: str = DEFAULT_USER_ID):
    """Apprend les poids depuis les guesses — sans modifier Gmail."""
    from session.mail_triage import learn_pending

    return learn_pending(user_id)
