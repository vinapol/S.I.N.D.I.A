"""Handler `POST /self/cycle/run` — lancement manuel sous flag + budget + owner."""
from __future__ import annotations

from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class SelfCycleRunBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    max_research: int = Field(default=1, ge=0, le=5)


def self_cycle_run(body: SelfCycleRunBody):
    from self_improve.config import is_enabled, is_owner_user, owner_user_id, refresh
    from self_improve.scheduler import run_background_cycle

    refresh()
    if not is_enabled():
        return {
            "ok": False,
            "ran": False,
            "error": "self_improve_disabled",
            "proposals": [],
        }
    if not is_owner_user(body.user_id):
        return {
            "ok": False,
            "ran": False,
            "error": "owner_required",
            "owner": owner_user_id(),
            "proposals": [],
        }
    return run_background_cycle(
        body.user_id,
        max_research=body.max_research,
        persist_proposals=True,
        require_owner=True,
    )
