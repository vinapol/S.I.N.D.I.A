"""Handler `POST /memory/relations/pair`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_pair_create(body: PairCreate):
    return add_pair(body.user_id, body.rel_name, body.left_el, body.right_el)
