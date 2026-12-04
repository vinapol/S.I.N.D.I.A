"""Handler `POST /memory/relations/instance`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_instance_create(body: InstanceCreate):
    return add_instance(
        body.user_id,
        body.element,
        body.set_name,
        media_uri=body.media_uri,
    )
