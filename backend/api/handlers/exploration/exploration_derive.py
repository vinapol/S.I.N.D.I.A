"""Handler `POST /exploration/challenges/derive`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_derive(user_id: str = DEFAULT_USER_ID, limit: int = 5):
    from exploration.derived_challenges import derive_from_project

    return derive_from_project(user_id, limit=limit)
