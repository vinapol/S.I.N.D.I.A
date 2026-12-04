"""Handler `DELETE /memory/relations/set_op`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_set_op_delete(result: str, user_id: str = DEFAULT_USER_ID):
    return delete_set_op(user_id=user_id, result=result)
