"""Handler `POST /assist/tools/requests/{request_id}/fulfill`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_tool_requests_fulfill(request_id: str, body: ToolRequestFulfill):
    from world.tool_request import fulfill

    return fulfill(
        body.user_id,
        request_id,
        tool_name=body.tool_name,
        conditions=body.conditions,
    )
