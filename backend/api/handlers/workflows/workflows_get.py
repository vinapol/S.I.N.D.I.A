"""Handler `GET /workflows/{workflow_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def workflows_get(workflow_id: str, user_id: str = DEFAULT_USER_ID):
    from world.workflow_graph import get_workflow

    out = get_workflow(workflow_id, user_id)
    if not out.get("ok"):
        raise HTTPException(status_code=404, detail=out.get("error", "introuvable"))
    return out
