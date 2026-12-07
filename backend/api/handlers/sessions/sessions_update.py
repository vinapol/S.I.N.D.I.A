"""Handler `PATCH /sessions/{session_id}`."""
from __future__ import annotations

from fastapi import HTTPException

from api._deps import *  # noqa: F403


def sessions_update(session_id: str, body: SessionUpdate):
    from session.history import update_conversation

    out = update_conversation(
        session_id,
        user_id=body.user_id,
        title=body.title,
        project_id=body.project_id,
        clear_project=body.clear_project,
    )
    if isinstance(out, dict) and out.get("forbidden"):
        raise HTTPException(status_code=403, detail="accès refusé")
    return out
