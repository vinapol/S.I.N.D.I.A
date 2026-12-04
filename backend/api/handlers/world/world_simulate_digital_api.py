"""Handler `POST /world/simulate/digital`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def world_simulate_digital_api(body: WorldSimulateDigitalBody):
    """P4 — contrefactuel multi-slots sur DigitalState (zéro WRITE)."""
    from world.simulate import simulate_digital

    return simulate_digital(
        body.user_id,
        overrides=body.overrides,
        text=body.text,
        horizon_s=body.horizon_s,
        run_causal=body.run_causal,
    )
