"""Handler `GET /prestations`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def prestations_list(user_id: str = DEFAULT_USER_ID):
    from tools.prestations import list_prestations

    return list_prestations(user_id=user_id)
