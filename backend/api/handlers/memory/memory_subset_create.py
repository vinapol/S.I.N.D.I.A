"""Handler `POST /memory/relations/subset`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_subset_create(body: SubsetCreate):
    return add_subset(body.user_id, body.child, body.parent)
