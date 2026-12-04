"""Handler `POST /assist/code/propose`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_code_propose(body: CodeApplyBody):
    from session.code_edit import propose_edit

    return propose_edit(
        body.user_id, body.message or "patch", path=body.path, content=body.content
    )
