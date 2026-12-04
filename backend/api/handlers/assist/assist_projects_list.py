"""Handler `GET /assist/projects`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_projects_list(user_id: str = DEFAULT_USER_ID):
    from session.projects import default_sindia_project, list_projects

    default_sindia_project(user_id)
    return list_projects(user_id)
