"""Handler `POST /assist/mail/triage/train-full`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_train_full(
    user_id: str = DEFAULT_USER_ID,
    limit: int | None = None,
    query: str | None = None,
):
    """Full-inbox : scan large + auto-learn des guesses nettes (sans Gmail)."""
    from session.mail_triage import train_full_inbox

    try:
        return train_full_inbox(user_id, limit=limit, query=query)
    except Exception as e:
        return {"ok": False, "error": str(e)}
