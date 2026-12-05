"""Handler `POST /memory/relations/pair`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from core.system_relations import SYSTEM_RELATION_CODE


def memory_pair_create(body: PairCreate):
    out = add_pair(body.user_id, body.rel_name, body.left_el, body.right_el)
    if out.get("code") == SYSTEM_RELATION_CODE:
        raise HTTPException(
            status_code=int(out.get("http_status") or 403),
            detail=out.get("error") or "relation système réservée",
        )
    return out
