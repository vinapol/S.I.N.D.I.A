"""Handler `POST /assist/digest/morning`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_digest_morning(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Pack quotidien + briefing du matin."""
    from world.digest import run_morning_digest

    return run_morning_digest(user_id, force=force)
