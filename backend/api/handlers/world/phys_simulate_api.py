"""Handler `POST /world/phys/simulate`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_simulate_api(body: PhysSimulateBody):
    from world.phys_state import get_state, make_scene, simulate_phys

    if body.from_saved and not body.scene:
        base = get_state(body.user_id)
    else:
        base = make_scene(body.scene or "chute")
    return simulate_phys(base, n=body.n, dt=body.dt)
