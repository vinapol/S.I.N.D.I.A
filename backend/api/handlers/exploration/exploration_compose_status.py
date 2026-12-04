"""Handler `GET /exploration/compose`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_compose_status(user_id: str = DEFAULT_USER_ID):
    """État causalité d'assemblage A⊕B⇒C."""
    from exploration import compose_causal

    return compose_causal.status(user_id=user_id)
