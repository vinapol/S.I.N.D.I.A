"""Handler `POST /world/decision/propose`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_decision_propose(user_id: str = DEFAULT_USER_ID, create_plan: bool = True):
    from world.decision import propose_top_action

    return propose_top_action(user_id, create_plan=create_plan)
