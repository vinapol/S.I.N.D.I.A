"""Handler `POST /cad/atelier/undo`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_atelier_undo_http(request: Request, body: CadAtelierUndoBody):
    from tools.cad_atelier import cad_atelier_undo

    result = cad_atelier_undo(
        current_user(request),
        part_id=body.part_id,
        mesh_id=body.mesh_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec undo"))
    return result
