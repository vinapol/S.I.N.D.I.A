"""Handler `GET /world/state`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_state_api(user_id: str = DEFAULT_USER_ID):
    """État monde : legacy (facettes) + DigitalState v1 (`state` slots) si flag ON."""
    from world.state import get_world_state

    return get_world_state(user_id)
