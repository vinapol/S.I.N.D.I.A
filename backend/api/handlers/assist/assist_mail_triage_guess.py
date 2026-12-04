"""Handler `POST /assist/mail/triage/{item_id}/guess`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_mail_triage_guess(item_id: str, body: MailTriageGuessBody):
    from session.mail_triage import set_guess

    return set_guess(body.user_id, item_id, body.guess)
