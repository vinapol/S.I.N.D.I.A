"""Handler `DELETE /assist/projects/{project_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_projects_delete(project_id: str, user_id: str = DEFAULT_USER_ID):
    from session.projects import delete_project

    return delete_project(user_id, project_id)
