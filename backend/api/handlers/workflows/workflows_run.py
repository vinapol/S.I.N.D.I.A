"""Handler `POST /workflows/{workflow_id}/run`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def workflows_run(workflow_id: str, body: WorkflowRunBody):
    from world.workflow_graph import run_workflow

    out = run_workflow(
        body.user_id,
        workflow_id,
        dry_run=body.dry_run,
        stop_on_error=body.stop_on_error,
        context=body.context,
    )
    if not out.get("ok") and out.get("error"):
        raise HTTPException(status_code=404, detail=out["error"])
    return out
