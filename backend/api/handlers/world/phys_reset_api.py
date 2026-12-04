"""Handler `POST /world/phys/reset`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_reset_api(body: PhysResetBody):
    from world.phys_state import reset_state

    st = reset_state(body.user_id, scene=body.scene)
    return {"ok": True, "state": st}
