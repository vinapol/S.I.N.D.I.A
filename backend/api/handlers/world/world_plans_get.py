"""Handler `GET /world/plans/{plan_id}`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def world_plans_get(plan_id: str, user_id: str = DEFAULT_USER_ID):
    from world.plan import get_plan

    return get_plan(user_id, plan_id)
