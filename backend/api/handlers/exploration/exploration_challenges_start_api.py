"""Handler `POST /exploration/challenges/start`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_start_api():
    """Démarre la boucle autonome Niveau 2 (kill switch LEVEL2_ENABLED requis)."""
    from exploration import engine as exploration_engine
    return exploration_engine.start_challenges()
