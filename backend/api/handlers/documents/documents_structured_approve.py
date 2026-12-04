"""Handler `POST /documents/structured/{plan_id}/approve`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_structured_approve(plan_id: str, user_id: str = DEFAULT_USER_ID):
    """HITL : exécute create_structured_document avec le XML stocké dans le plan."""
    from documents.structured import approve_structured_document

    return approve_structured_document(user_id=user_id, plan_id=plan_id)
