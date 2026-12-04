"""Handler `POST /world/decision/next`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_decision_next(
    user_id: str = DEFAULT_USER_ID,
    execute: bool = True,
    force: bool = False,
):
    """DecideNext : observe → top-1 → exécute (safe) ou notifie HITL."""
    from world.decision import decide_next

    return decide_next(user_id, execute=execute, force=force)
