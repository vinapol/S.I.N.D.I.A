"""Handler `POST /assist/daily/ensure`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_daily_ensure(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Seed idempotent du pack du jour (+ veille marché si active)."""
    from world.daily_objectives import ensure_daily_objectives

    return ensure_daily_objectives(user_id, force=force)
