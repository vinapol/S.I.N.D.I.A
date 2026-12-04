"""Handler `GET /world/decision`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_decision_rank(user_id: str = DEFAULT_USER_ID, limit: int = 5):
    """Couche E[U] : classement des coups légaux (HITL)."""
    from world.decision import rank_moves

    return rank_moves(user_id, limit=limit)
