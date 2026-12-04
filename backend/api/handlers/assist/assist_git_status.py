"""Handler `GET /assist/git/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_git_status():
    from session.git_remote import token_status

    return token_status()
