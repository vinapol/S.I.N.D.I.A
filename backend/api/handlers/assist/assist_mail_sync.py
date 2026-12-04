"""Handler `POST /assist/mail/sync`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_sync(user_id: str = DEFAULT_USER_ID):
    """Détecte les réponses Gmail sur les fils suivis → statut replied."""
    from memory.mail_threads import sync_replies

    return sync_replies(user_id)
