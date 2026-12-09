"""Handler `POST /cad/atelier/op`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_atelier_op_http(request: Request, body: CadAtelierOpBody):
    from tools.cad_atelier import cad_atelier_op

    result = cad_atelier_op(
        current_user(request),
        part_id=body.part_id,
        mesh_id=body.mesh_id,
        op=body.op,
        face=body.face,
        distance=body.distance,
        height=body.height,
        radius=body.radius,
        length=body.length,
        diameter=body.diameter,
        depth=body.depth,
        inset=body.inset,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
        x=body.x,
        y=body.y,
        z=body.z,
        cbore_diameter=body.cbore_diameter,
        cbore_depth=body.cbore_depth,
        entities=body.entities,
        tool=body.tool,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec op"))
    return result
