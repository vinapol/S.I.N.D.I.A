"""Handler `GET /assist/tools/requests/{request_id}/spec`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_tool_requests_spec(request_id: str, user_id: str = DEFAULT_USER_ID):
    from world.tool_request import read_spec_markdown

    return read_spec_markdown(user_id, request_id)
