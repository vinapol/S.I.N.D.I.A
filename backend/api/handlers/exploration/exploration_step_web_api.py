"""Handler `POST /exploration/step-web`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_step_web_api(user_id: str = DEFAULT_USER_ID):
    from exploration import engine as exploration_engine
    return exploration_engine.step_web(user_id=user_id)
