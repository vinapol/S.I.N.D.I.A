"""Handler `POST /cad/atelier/set_ops`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_atelier_set_ops_http(body: CadAtelierSetOpsBody):
    from tools.cad_atelier import cad_atelier_set_ops

    result = cad_atelier_set_ops(
        body.user_id,
        part_id=body.part_id,
        ops=body.ops,
        keep=body.keep,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec set_ops"))
    return result
