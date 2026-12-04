"""Handler `POST /world/ops/{op_id}/reject`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_ops_reject(op_id: str, user_id: str = DEFAULT_USER_ID):
    from world.ops import decide_op

    return decide_op(user_id, op_id, accept=False)
