"""Handler `POST /memory/relations/set_op`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_set_op_create(body: SetOpCreate):
    return add_set_op(body.user_id, body.result, body.op, body.left, body.right)
