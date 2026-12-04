"""Handler `GET /world/state/snapshots`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_state_snapshots_api(user_id: str = DEFAULT_USER_ID, limit: int = 20):
    """P1 — snapshots d'audit DigitalState (si table + flag)."""
    from world.continuous import list_snapshots

    return list_snapshots(user_id, limit=limit)
