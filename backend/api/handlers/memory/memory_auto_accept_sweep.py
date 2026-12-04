"""Handler `POST /memory/auto-accept/sweep`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_auto_accept_sweep(user_id: str = DEFAULT_USER_ID, limit: int = 50):
    """Balaye les pending éligibles (support / taux / source)."""
    from memory import auto_accept

    return auto_accept.sweep(user_id, limit=limit)
