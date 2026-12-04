"""Handler `POST /assist/projects/{project_id}/activate`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_projects_activate(project_id: str, user_id: str = DEFAULT_USER_ID):
    from session.projects import activate_project

    return activate_project(user_id, project_id)
