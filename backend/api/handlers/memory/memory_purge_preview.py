"""Handler `GET /memory/purge/preview`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_purge_preview(user_id: str = DEFAULT_USER_ID):
    from memory.purge import preview as purge_preview

    return purge_preview(user_id)
