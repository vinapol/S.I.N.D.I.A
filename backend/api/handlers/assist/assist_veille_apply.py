"""Handler `POST /assist/veille/apply`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_veille_apply(user_id: str = DEFAULT_USER_ID):
    """Sujets + seeds URL de veille marché Techer → exploration web."""
    from session.themes import apply_veille_to_exploration

    return apply_veille_to_exploration(user_id)
