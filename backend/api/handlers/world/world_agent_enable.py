"""Handler `POST /world/agent/enable`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def world_agent_enable(
    user_id: str = DEFAULT_USER_ID,
    on: bool = True,
    scopes: str | None = None,
):
    from world.agent_mode import agent_enable

    return agent_enable(user_id, on=on, scopes=scopes)
