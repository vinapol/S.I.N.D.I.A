"""Handler `GET /world/plans`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_plans_list(user_id: str = DEFAULT_USER_ID, statut: str = "pending"):
    from world.plan import list_plans

    return list_plans(user_id, statut=statut)
