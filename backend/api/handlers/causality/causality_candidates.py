"""Handler `GET /causality/candidates`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_candidates(statut: str = "pending", user_id: str = DEFAULT_USER_ID):
    """Candidates causales apprises des mesures (Phase 7, file de validation)."""
    return causality_learn.list_candidates(user_id=user_id, statut=statut)
