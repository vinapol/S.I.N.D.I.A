"""Handler `POST /workflows`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def workflows_register(body: WorkflowRegisterBody):
    from world.workflow_graph import register_workflow

    out = register_workflow(
        body.user_id,
        name=body.name,
        steps=body.steps,
        description=body.description,
        source=body.source,
        workflow_id=body.workflow_id,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error", "invalid"))
    return out
