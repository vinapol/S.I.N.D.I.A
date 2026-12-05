"""Handler `POST /memory/candidates/{candidate_id}/accept`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from core.system_relations import SYSTEM_RELATION_CODE


def memory_candidates_accept(candidate_id: str, user_id: str = DEFAULT_USER_ID):
    """Valide une candidate : écrit la relation dans le graphe."""
    out = decide_candidate(user_id=user_id, candidate_id=candidate_id, accept=True)
    if out.get("code") == SYSTEM_RELATION_CODE:
        raise HTTPException(
            status_code=int(out.get("http_status") or 403),
            detail=out.get("error") or "relation système réservée",
        )
    return out
