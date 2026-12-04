"""Handler `GET /memory/consolidation/proposals`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def consolidation_proposals_list(
    user_id: str = DEFAULT_USER_ID, statut: str = "pending", limit: int = 50
):
    return consolidation_engine.list_proposals(
        user_id=user_id, statut=statut, limit=limit
    )
