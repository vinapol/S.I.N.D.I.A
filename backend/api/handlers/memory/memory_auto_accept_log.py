"""Handler `GET /memory/auto-accept/log`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_auto_accept_log(
    user_id: str = DEFAULT_USER_ID,
    kind: str = "relation",
    limit: int = 50,
):
    """Revue a posteriori des acceptations automatiques."""
    from memory import auto_accept

    return auto_accept.list_auto_accepted(user_id, kind=kind, limit=limit)
