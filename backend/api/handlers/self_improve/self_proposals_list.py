"""Handler `GET /self/proposals`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def self_proposals_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str | None = None,
    limit: int = 50,
):
    from self_improve.proposals import list_proposals

    return list_proposals(user_id, statut=statut, limit=limit)
