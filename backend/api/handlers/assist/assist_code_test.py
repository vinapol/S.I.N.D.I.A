"""Handler `POST /assist/code/test`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_code_test(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import run_project_tests

    return run_project_tests(user_id)
