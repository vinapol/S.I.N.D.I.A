"""Handler `DELETE /memory/facts/{fact_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_facts_delete(fact_id: str, user_id: str = DEFAULT_USER_ID):
    return delete_fact_row(user_id=user_id, fact_id=fact_id)
