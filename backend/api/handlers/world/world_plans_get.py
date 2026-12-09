"""Handler `GET /world/plans/{plan_id}`."""
from __future__ import annotations

from fastapi import Request

from api._deps import *  # noqa: F403


def world_plans_get(plan_id: str, request: Request):
    from auth.bind_user import current_user
    from world.plan import get_plan

    return get_plan(current_user(request), plan_id)
