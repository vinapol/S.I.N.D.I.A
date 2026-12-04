"""Handler `GET /world/ops`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def world_ops_list(user_id: str = DEFAULT_USER_ID):
    """P2 — opérateurs d'état HITL en attente."""
    from world.ops import list_pending_ops

    return list_pending_ops(user_id)
