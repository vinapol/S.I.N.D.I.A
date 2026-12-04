"""Handler `GET /assist/mail/relances`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_relances(user_id: str = DEFAULT_USER_ID, limit: int = 20):
    """Relances dues selon l'horloge propre (SINDIA_NOW / maintenant)."""
    from memory.mail_threads import due_relances

    return due_relances(user_id, limit=limit)
