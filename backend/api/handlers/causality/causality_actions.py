"""Handler `GET /causality/actions`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_actions(user_id: str = DEFAULT_USER_ID):
    return causality_engine.actions_en_attente(user_id=user_id)
