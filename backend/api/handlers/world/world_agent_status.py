"""Handler `GET /world/agent/status`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def world_agent_status(user_id: str = DEFAULT_USER_ID):
    from world.agent_mode import agent_status

    return agent_status(user_id)
