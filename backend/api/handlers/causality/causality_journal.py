"""Handler `GET /causality`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_journal(user_id: str = DEFAULT_USER_ID):
    """Journal causal : capteurs + graphe (règles / applications / équiv)."""
    from causality.graph_causal import merge_causal_journals

    sensor = causality_engine.journal(user_id=user_id)
    return merge_causal_journals(sensor, user_id)
