"""Handler `GET /assist/themes`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_themes():
    """Playbooks métier (organisation, mail, prospection)."""
    from session.themes import themes_status

    return themes_status()
