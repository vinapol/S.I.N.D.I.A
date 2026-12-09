"""Handler `POST /world/plans`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_plans_create(body: WorldPlanBody):
    from world.plan import format_plan_reply, propose_plan
    from world.plan_generate import parse_doc_hints

    hints = {}
    if body.document_id:
        hints["document_id"] = body.document_id.strip()
    if body.filename:
        hints["filename"] = body.filename.strip()
    parsed = parse_doc_hints(body.goal, hints or None)
    res = propose_plan(body.user_id, body.goal, doc_hints=parsed or None)
    out = dict(res)
    out["reply"] = format_plan_reply(res)
    return out
