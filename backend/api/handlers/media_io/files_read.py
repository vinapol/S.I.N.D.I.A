"""Handler `POST /files/read`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def files_read(body: FileReadBody):
    from tools.file_ops import read_local_file

    return read_local_file(
        user_id=body.user_id,
        path=body.path,
        max_chars=body.max_chars or 0,
    )
