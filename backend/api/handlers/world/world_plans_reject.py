"""Handler `POST /world/plans/{plan_id}/reject`."""
from __future__ import annotations

from fastapi import Query
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class PlanRejectBody(BaseModel):
    reason: str | None = Field(
        default=None,
        max_length=200,
        description="Raison du refus (ex. irréaliste) — crée une candidate lexique HITL",
    )


def world_plans_reject(
    plan_id: str,
    user_id: str = DEFAULT_USER_ID,
    body: PlanRejectBody | None = None,
    reason: str | None = Query(default=None),
):
    from world.plan import decide_plan

    why = (body.reason if body and body.reason else None) or reason
    return decide_plan(user_id, plan_id, accept=False, reason=why)
