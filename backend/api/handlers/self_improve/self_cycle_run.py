"""Handler `POST /self/cycle/run` — lancement manuel sous flag + budget + owner."""
from __future__ import annotations

from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class SelfCycleRunBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    max_research: int = Field(default=1, ge=0, le=5)


def self_cycle_run(body: SelfCycleRunBody):
    """Réservé au propriétaire — identité jeton prioritaire (F10)."""
    from auth.bind_user import peek_bound_user
    from self_improve.config import (
        UserIdRequired,
        is_enabled,
        is_owner_user,
        owner_user_id,
        refresh,
        require_user_id,
    )
    from self_improve.scheduler import run_background_cycle

    refresh()
    if not is_enabled():
        return {
            "ok": False,
            "ran": False,
            "error": "self_improve_disabled",
            "proposals": [],
        }

    # F10 : ne jamais faire confiance au seul body.user_id client.
    bound = peek_bound_user()
    try:
        uid = require_user_id(bound or body.user_id)
    except UserIdRequired:
        return {
            "ok": False,
            "ran": False,
            "error": "owner_required",
            "owner": owner_user_id(),
            "proposals": [],
        }
    if bound:
        uid = bound
    if not is_owner_user(uid):
        return {
            "ok": False,
            "ran": False,
            "error": "owner_required",
            "owner": owner_user_id(),
            "proposals": [],
        }
    return run_background_cycle(
        uid,
        max_research=body.max_research,
        persist_proposals=True,
        require_owner=True,
    )
