"""Handler `GET /memory/relations`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_relations_list(user_id: str = DEFAULT_USER_ID):
    return list_relations(user_id=user_id)
