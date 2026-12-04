"""Handler `POST /causality/candidates/{candidate_id}/accept`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def causality_candidate_accept(candidate_id: str, body: CandidateDecision):
    """Accept → règle causale écrite (confiance initiale 0.30)."""
    return causality_learn.decide_candidate(
        user_id=body.user_id, candidate_id=candidate_id, accept=True,
    )
