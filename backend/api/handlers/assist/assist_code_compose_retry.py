"""Handler `POST /assist/code/compose/retry`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_compose_retry(user_id: str = DEFAULT_USER_ID):
    from session.code_compose import retry_compose_after_tests

    return retry_compose_after_tests(user_id)
