"""Handler `POST /memory/facts`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_facts_create(body: FactCreate):
    # #45 — source client ignorée ; canal HTTP → toujours « user »
    return create_memory(
        content=body.content,
        tags=body.tags,
        user_id=body.user_id,
        source=body.source,
        confiance=body.confiance,
        valid_from=body.valid_from,
        valid_until=body.valid_until,
        channel="user_api",
    )
