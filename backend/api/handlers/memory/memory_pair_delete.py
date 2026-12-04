"""Handler `DELETE /memory/relations/pair`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_pair_delete(
    rel_name: str, left_el: str, right_el: str, user_id: str = DEFAULT_USER_ID
):
    return delete_pair(
        user_id=user_id, rel_name=rel_name, left_el=left_el, right_el=right_el
    )
