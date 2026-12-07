"""Handler `DELETE /sessions/{session_id}`."""
from __future__ import annotations

from fastapi import HTTPException

from api._deps import *  # noqa: F403


def sessions_delete(session_id: str, user_id: str = DEFAULT_USER_ID):
    out = delete_conversation(session_id, user_id=user_id)
    if isinstance(out, dict) and out.get("forbidden"):
        raise HTTPException(status_code=403, detail="accès refusé")
    return out
