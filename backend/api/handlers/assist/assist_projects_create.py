"""Handler `POST /assist/projects`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_projects_create(body: ProjectBody):
    from session.projects import create_project

    return create_project(
        user_id=body.user_id,
        name=body.name,
        kind=body.kind,
        description=body.description,
        root_path=body.root_path,
        stack=body.stack,
        targets=body.targets,
        test_cmd=body.test_cmd,
        lint_cmd=body.lint_cmd,
        ignore_globs=body.ignore_globs,
        remote_provider=body.remote_provider,
        remote_url=body.remote_url,
        default_branch=body.default_branch,
        activate=body.activate,
    )
