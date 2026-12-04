"""Handler `POST /assist/digest/run`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_digest_run(
    kind: str = "morning",
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
):
    """Lance un digest : kind=morning|evening."""
    from world.digest import run_digest

    return run_digest(kind, user_id, force=force)
