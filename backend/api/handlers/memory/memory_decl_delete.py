"""Handler `DELETE /memory/relations/decl`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_decl_delete(name: str, user_id: str = DEFAULT_USER_ID):
    return delete_decl(user_id=user_id, name=name)
