"""Handler `POST /memory/purge`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_purge_run(body: MemoryPurgeBody | None = None):
    from memory.purge import run as purge_run

    body = body or MemoryPurgeBody()
    return purge_run(body.user_id, dry_run=body.dry_run)
