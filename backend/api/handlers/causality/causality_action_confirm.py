"""Handler `POST /causality/actions/{action_id}/confirm`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_action_confirm(action_id: str, body: ActionDecision):
    return causality_engine.decider_action(
        user_id=body.user_id, action_id=action_id, approuve=True,
    )
