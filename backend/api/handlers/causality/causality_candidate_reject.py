"""Handler `POST /causality/candidates/{candidate_id}/reject`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_candidate_reject(candidate_id: str, body: CandidateDecision):
    """Reject → la paire (antécédent, conséquent) n'est plus jamais proposée."""
    return causality_learn.decide_candidate(
        user_id=body.user_id, candidate_id=candidate_id, accept=False,
    )
