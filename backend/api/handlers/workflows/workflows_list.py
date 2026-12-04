"""Handler `GET /workflows`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403




def workflows_list(user_id: str = DEFAULT_USER_ID):
    from world.workflow_graph import list_workflows

    return list_workflows(user_id)
