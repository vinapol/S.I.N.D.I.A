"""Handler `POST /tools/run_python`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def tools_run_python(request: Request, body: RunPythonBody):
    """Console Python. L'exécution sur l'hôte est désactivée."""
    from tools.run_python import run_python

    uid = current_user(request)
    return run_python(
        uid,
        code=body.code or None,
        path=body.path,
        timeout_s=body.timeout_s,
    )
