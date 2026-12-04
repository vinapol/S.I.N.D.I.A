"""Handler `POST /cad/atelier/export_step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_atelier_export_step_http(body: CadAtelierExportBody):
    from tools.cad_atelier import cad_atelier_export_step

    result = cad_atelier_export_step(
        body.user_id,
        part_id=body.part_id,
        mesh_id=body.mesh_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec STEP"))
    return result
