"""Handler `GET /assist/codeur/suivi`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_codeur_suivi(
    include_closed: bool = False,
    limit: int = 40,
):
    """Pitches Codeur → Texer prêts à ouvrir / répondre (pas d'envoi auto)."""
    from world.slack_codeur import list_codeur_suivi

    return list_codeur_suivi(include_closed=include_closed, limit=limit)
