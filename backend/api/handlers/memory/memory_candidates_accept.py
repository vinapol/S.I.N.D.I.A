"""Handler `POST /memory/candidates/{candidate_id}/accept`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_candidates_accept(candidate_id: str, user_id: str = DEFAULT_USER_ID):
    """Valide une candidate : écrit la relation dans le graphe."""
    return decide_candidate(user_id=user_id, candidate_id=candidate_id, accept=True)
