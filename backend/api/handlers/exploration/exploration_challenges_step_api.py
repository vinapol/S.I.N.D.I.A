"""Handler `POST /exploration/challenges/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_step_api(user_id: str = DEFAULT_USER_ID):
    """Résout un challenge immédiatement : génère → exécute → stocke (isolé)."""
    from exploration import engine as exploration_engine
    return exploration_engine.step_challenge_isolated(user_id=user_id)
