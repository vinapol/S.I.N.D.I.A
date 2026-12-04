"""Handler `POST /exploration/compose/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_compose_step(user_id: str = DEFAULT_USER_ID):
    """Un essai A⊕B⇒C isolé (LLM + sandbox)."""
    from exploration import compose_causal

    return compose_causal.step_isolated(user_id=user_id)
