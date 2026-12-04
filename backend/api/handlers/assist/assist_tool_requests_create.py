"""Handler `POST /assist/tools/requests`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_tool_requests_create(body: ToolRequestCreate):
    from world.tool_request import propose_request

    return propose_request(
        body.user_id,
        intent=body.intent,
        why=body.why or body.intent,
        name_hint=body.name_hint,
        args_schema=body.args_schema,
        source=body.source,
        priority=body.priority,
    )
