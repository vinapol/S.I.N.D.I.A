"""Handler `POST /files/write`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def files_write(body: FileWriteBody):
    """Écrit un fichier local (HITL depuis l'éditeur de code du chat)."""
    from tools.file_ops import create_file

    return create_file(
        user_id=body.user_id,
        path=body.path,
        content=body.content,
        append=body.append,
    )
