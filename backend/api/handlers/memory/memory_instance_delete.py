"""Handler `DELETE /memory/relations/instance`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_instance_delete(element: str, set_name: str, user_id: str = DEFAULT_USER_ID):
    return delete_instance(user_id=user_id, element=element, set_name=set_name)
