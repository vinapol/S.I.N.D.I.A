"""Handler `POST /assist/tools/requests/{request_id}/decide`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_tool_requests_decide(request_id: str, body: ToolRequestDecide):
    from world.tool_request import decide

    return decide(body.user_id, request_id, accept=body.accept)
