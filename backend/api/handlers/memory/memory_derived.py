"""Handler `GET /memory/derived`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_derived(user_id: str = DEFAULT_USER_ID, cap: int = 100):
    """Graphe dérivé par le moteur : assertions + tout ce qui s'en déduit."""
    return derive_graph(user_id, cap=max(1, min(cap, 500)), new_only=False)
