"""Handler `POST /workflows/explore`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def workflows_explore(body: WorkflowExploreBody):
    """Exploration IA de l'index → propositions de workflows (actions réelles)."""
    from world.workflow_graph import explore_workflows

    return explore_workflows(
        body.user_id,
        register=body.persist,
        query=body.query,
        limit=max(1, min(int(body.limit or 8), 20)),
    )
