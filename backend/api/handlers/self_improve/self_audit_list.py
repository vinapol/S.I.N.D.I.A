"""Handler `GET /self/audit`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def self_audit_list(
    user_id: str = DEFAULT_USER_ID,
    phase: str | None = None,
    limit: int = 100,
):
    from self_improve.audit import budget_limits, current_usage, list_audit

    rows = list_audit(user_id=user_id, phase=phase, limit=limit)
    return {
        "ok": True,
        "items": rows,
        "usage": current_usage(),
        "limits": budget_limits(),
    }
