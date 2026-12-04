"""Handler `POST /world/plans`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_plans_create(body: WorldPlanBody):
    from world.plan import format_plan_reply, propose_plan

    res = propose_plan(body.user_id, body.goal)
    out = dict(res)
    out["reply"] = format_plan_reply(res)
    return out
