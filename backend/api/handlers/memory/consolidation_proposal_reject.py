"""Handler `POST /memory/consolidation/proposals/{proposal_id}/reject`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def consolidation_proposal_reject(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    return consolidation_engine.decide_proposal(
        user_id=user_id, proposal_id=proposal_id, accept=False
    )
