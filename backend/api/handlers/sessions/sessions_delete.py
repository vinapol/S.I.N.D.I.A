"""Handler `DELETE /sessions/{session_id}`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def sessions_delete(session_id: str, user_id: str = DEFAULT_USER_ID):
    return delete_conversation(session_id, user_id=user_id)
