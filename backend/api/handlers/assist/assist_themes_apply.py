"""Handler `POST /assist/themes/apply`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_themes_apply(user_id: str = DEFAULT_USER_ID):
    """Applique les sujets d'errance métier au moteur d'exploration."""
    from session.themes import apply_themes_to_exploration

    return apply_themes_to_exploration(user_id)
