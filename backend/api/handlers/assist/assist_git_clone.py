"""Handler `POST /assist/git/clone`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_git_clone(body: GitCloneBody):
    from session.git_remote import clone_repo

    return clone_repo(
        body.provider,
        clone_url=body.clone_url,
        name=body.name,
        user_id=body.user_id,
        default_branch=body.default_branch,
        activate=body.activate,
    )
