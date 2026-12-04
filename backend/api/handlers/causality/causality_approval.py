"""Handler `POST /causality/approvals`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_approval(body: ToolApproval):
    return causality_engine.upsert_approbation(
        user_id=body.user_id, tool_name=body.tool_name, approuve=body.approuve,
    )
