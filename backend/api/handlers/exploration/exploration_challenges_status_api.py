"""Handler `GET /exploration/challenges`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_status_api(user_id: str = DEFAULT_USER_ID):
    """Retourne l'état du Niveau 2 (liste challenges + stats snippets)."""
    from exploration import engine as exploration_engine
    return exploration_engine.challenges_status(user_id=user_id)
