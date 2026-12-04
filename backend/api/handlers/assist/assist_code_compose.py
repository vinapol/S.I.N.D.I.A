"""Handler `POST /assist/code/compose`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_compose(body: CodeApplyBody):
    """Plan → snippets → squelette HITL (assemblage)."""
    from session.code_compose import compose_proposal

    return compose_proposal(
        body.user_id, body.message or "compose", path=body.path
    )
