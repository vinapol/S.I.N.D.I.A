"""Handler `PATCH /memory/facts/{fact_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_facts_update(fact_id: str, body: FactUpdate):
    return update_fact(
        user_id=body.user_id,
        fact_id=fact_id,
        content=body.content,
        tags=body.tags,
        valid_until=body.valid_until,
        confiance=body.confiance,
    )
