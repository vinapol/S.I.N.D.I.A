"""Handler `POST /assist/mail/triage/purge-noise`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_purge_noise(user_id: str = DEFAULT_USER_ID):
    """Retire les ∈ promo/utile/incertain dont l'élément est du bruit lexical."""
    from world.mail_learn import purge_noise_weights

    return purge_noise_weights(user_id)
