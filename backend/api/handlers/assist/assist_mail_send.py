"""Handler `POST /assist/mail/send`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_mail_send(body: MailSendBody):
    """Envoi HITL depuis le bouton Envoyer (prend en compte les edits du panneau)."""
    from session.assist import confirm_mail_send, parse_draft_panel

    to, subject, content = body.to, body.subject, body.body
    if body.panel:
        parsed = parse_draft_panel(body.panel)
        to = to or parsed.get("to") or None
        subject = subject if subject is not None else parsed.get("subject")
        content = content if content is not None else parsed.get("body")
    return confirm_mail_send(
        user_id=body.user_id,
        to=to,
        subject=subject,
        body=content,
    )
