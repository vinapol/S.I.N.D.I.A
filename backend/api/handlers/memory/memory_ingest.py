"""Handler `POST /memory/ingest`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_ingest(req: MemoryIngestRequest):
    # #45 — ingest = doc/upload ; ``user`` réservé à ``POST /memory/facts``
    from memory.trust import resolve_fact_source

    claimed = (req.source or "").strip()
    low = claimed.casefold()
    if low.startswith("web:") or low == "web":
        source = resolve_fact_source(channel="web", claimed=claimed)
    else:
        # Défaut ``doc:upload`` (y compris claim vide / élevé)
        source = resolve_fact_source(channel="doc", claimed=claimed or "upload")
    return ingest_text(
        user_id=req.user_id,
        texte=req.text,
        source=source,
        titre=req.title,
        tags=req.tags,
        max_faits=req.max_faits,
    )
