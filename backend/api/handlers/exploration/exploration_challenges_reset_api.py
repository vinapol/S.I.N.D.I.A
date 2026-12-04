"""Handler `POST /exploration/challenges/reset`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_reset_api():
    """Remet la file de challenges à zéro (conserve les snippets SQL)."""
    from exploration import engine as exploration_engine
    return exploration_engine.reset_challenges()
