"""Handler `POST /cad/atelier/set_ops`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_atelier_set_ops_http(request: Request, body: CadAtelierSetOpsBody):
    from tools.cad_atelier import cad_atelier_set_ops

    result = cad_atelier_set_ops(
        current_user(request),
        part_id=body.part_id,
        ops=body.ops,
        keep=body.keep,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec set_ops"))
    return result
