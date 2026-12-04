"""Handler `GET /assist/git/repos`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_git_repos(provider: str = "github", limit: int = 30):
    from session.git_remote import list_repos

    return list_repos(provider, limit=limit)
