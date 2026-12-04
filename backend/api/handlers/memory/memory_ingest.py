"""Handler `POST /memory/ingest`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_ingest(req: MemoryIngestRequest):
    return ingest_text(
        user_id=req.user_id,
        texte=req.text,
        source=req.source,
        titre=req.title,
        tags=req.tags,
        max_faits=req.max_faits,
    )
