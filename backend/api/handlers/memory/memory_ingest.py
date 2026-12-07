"""Handler `POST /memory/ingest`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_ingest(req: MemoryIngestRequest):
    # #45 — ne pas faire confiance à une source « graphe » / élevée côté client
    from memory.trust import resolve_fact_source

    claimed = (req.source or "").strip()
    low = claimed.casefold()
    if low.startswith("web:") or low == "web":
        source = resolve_fact_source(channel="web", claimed=claimed)
    elif low.startswith("doc:") or low == "doc":
        source = resolve_fact_source(channel="doc", claimed=claimed)
    else:
        source = resolve_fact_source(channel="user_api", claimed=claimed)
    return ingest_text(
        user_id=req.user_id,
        texte=req.text,
        source=source,
        titre=req.title,
        tags=req.tags,
        max_faits=req.max_faits,
    )
