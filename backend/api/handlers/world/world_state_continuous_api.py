"""Handler `GET /world/state/continuous`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_state_continuous_api(user_id: str = DEFAULT_USER_ID):
    """P1 — dernier s_t projeté post-tick (cache processus), ou null."""
    from world.continuous import get_cached_state, continuous_enabled

    cached = get_cached_state(user_id)
    return {
        "ok": True,
        "enabled": continuous_enabled(),
        "state": cached,
    }
