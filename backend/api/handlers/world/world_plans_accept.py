"""Handler `POST /world/plans/{plan_id}/accept`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_plans_accept(plan_id: str, user_id: str = DEFAULT_USER_ID):
    from world.plan import decide_plan

    return decide_plan(user_id, plan_id, accept=True)
