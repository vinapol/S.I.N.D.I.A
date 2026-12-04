"""Handler `POST /assist/git/token`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_git_token(body: GitTokenBody):
    from session.git_remote import set_token

    return set_token(body.provider, body.token)
