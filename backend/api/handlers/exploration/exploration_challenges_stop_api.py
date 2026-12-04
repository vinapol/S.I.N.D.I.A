"""Handler `POST /exploration/challenges/stop`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_stop_api():
    """Met en pause la boucle autonome Niveau 2."""
    from exploration import engine as exploration_engine
    return exploration_engine.stop_challenges()
