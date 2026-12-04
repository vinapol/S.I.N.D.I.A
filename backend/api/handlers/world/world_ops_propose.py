"""Handler `POST /world/ops`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_ops_propose(body: WorldOpBody):
    """P2 — propose un opérateur sur s_t (pending HITL)."""
    from world.ops import propose_op

    return propose_op(
        body.user_id,
        kind=body.kind,
        slot_id=body.slot_id,
        value=body.value,
        delta=body.delta,
        reason=body.reason,
    )
