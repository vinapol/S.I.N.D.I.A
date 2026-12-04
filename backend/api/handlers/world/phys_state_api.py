"""Handler `GET /world/phys/state`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_state_api(user_id: str = DEFAULT_USER_ID):
    from world.phys_state import get_state
    from world.phys_predict import phys_status

    st = get_state(user_id)
    return {"ok": True, "state": st, "status": phys_status(user_id)}
