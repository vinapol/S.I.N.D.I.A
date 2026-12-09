"""Handler `POST /world/plans`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_plans_create(body: WorldPlanBody, request: Request):
    from auth.bind_user import current_user
    from memory.documents import resolve_document_path
    from world.plan import format_plan_reply, propose_plan
    from world.plan_generate import parse_doc_hints

    user_id = current_user(request)
    hints = {}
    if body.document_id:
        doc_id = body.document_id.strip()
        owned = resolve_document_path(user_id=user_id, document_id=doc_id)
        if not owned.get("ok"):
            raise HTTPException(status_code=404, detail="document introuvable")
        hints["document_id"] = doc_id
    if body.filename:
        hints["filename"] = body.filename.strip()
    parsed = parse_doc_hints(body.goal, hints or None)
    res = propose_plan(user_id, body.goal, doc_hints=parsed or None)
    out = dict(res)
    out["reply"] = format_plan_reply(res)
    return out
