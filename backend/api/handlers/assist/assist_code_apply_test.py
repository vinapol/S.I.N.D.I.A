"""Handler `POST /assist/code/apply-test`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_apply_test(user_id: str = DEFAULT_USER_ID):
    from session.code_compose import apply_and_test

    return apply_and_test(user_id)
