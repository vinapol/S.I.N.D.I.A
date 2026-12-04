"""Handler `GET /memory/candidates`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_candidates_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
    limit: int = 50,
    offset: int = 0,
):
    """File de validation : relations proposées (pagination limit/offset)."""
    return list_candidates(
        user_id=user_id, statut=statut, limit=limit, offset=offset
    )
