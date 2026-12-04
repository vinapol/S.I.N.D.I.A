"""Handler `POST /memory/relations/decl`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_decl_create(body: DeclCreate):
    return add_relation_decl(body.user_id, body.name, body.domain, body.codomain)
