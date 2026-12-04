"""Handler `GET /assist/tools/requests`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_tool_requests_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
    limit: int = 30,
):
    from world.tool_request import list_requests

    return list_requests(user_id, statut=statut, limit=limit)
