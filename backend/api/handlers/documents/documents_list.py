"""Handler `GET /documents`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_list(user_id: str = DEFAULT_USER_ID):
    return list_documents(user_id=user_id)
