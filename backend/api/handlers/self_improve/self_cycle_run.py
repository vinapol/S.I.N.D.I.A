"""Handler `POST /self/cycle/run` — lancement manuel sous flag + budget."""
from __future__ import annotations

from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class SelfCycleRunBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    max_research: int = Field(default=1, ge=0, le=5)


def self_cycle_run(body: SelfCycleRunBody):
    from self_improve.config import is_enabled, refresh
    from self_improve.scheduler import run_background_cycle

    refresh()
    if not is_enabled():
        return {
            "ok": False,
            "ran": False,
            "error": "self_improve_disabled",
            "proposals": [],
        }
    return run_background_cycle(
        body.user_id,
        max_research=body.max_research,
        persist_proposals=True,
    )
