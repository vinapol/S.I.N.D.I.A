"""Handler `DELETE /memory/relations/subset`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_subset_delete(child: str, parent: str, user_id: str = DEFAULT_USER_ID):
    return delete_subset(user_id=user_id, child=child, parent=parent)
