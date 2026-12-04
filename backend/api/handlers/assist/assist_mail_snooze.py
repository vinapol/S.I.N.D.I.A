"""Handler `POST /assist/mail/threads/{thread_id}/snooze`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_mail_snooze(thread_id: str, body: MailThreadAction):
    from memory.mail_threads import snooze

    return snooze(body.user_id, thread_id, days=body.days)
