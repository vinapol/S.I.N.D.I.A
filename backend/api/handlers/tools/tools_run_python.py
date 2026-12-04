"""Handler `POST /tools/run_python`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def tools_run_python(body: RunPythonBody):
    """Console / exécuteur Python sandboxé (whitelist stdlib)."""
    from tools.run_python import run_python

    return run_python(
        body.user_id or DEFAULT_USER_ID,
        code=body.code or None,
        path=body.path,
        timeout_s=body.timeout_s,
    )
