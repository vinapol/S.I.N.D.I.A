"""Handler `POST /world/agent/tick`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def world_agent_tick(
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
    execute: bool = True,
    drain: bool = True,
):
    from world.agent_mode import agent_tick_tool

    return agent_tick_tool(
        user_id, force=force, execute=execute, drain=drain
    )
