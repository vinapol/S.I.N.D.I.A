"""Handler `GET /invoices`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def invoices_list(user_id: str = DEFAULT_USER_ID, client: str | None = None, limit: int = 50):
    from memory.invoices import list_invoices

    return list_invoices(user_id=user_id, client=client, limit=limit)
