"""Handler `POST /cad/atelier/new`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_atelier_new_http(request: Request, body: CadAtelierNewBody):
    from tools.cad_atelier import cad_atelier_new

    return cad_atelier_new(
        current_user(request),
        name=body.name,
        kind=body.kind,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
        width=body.width,
        depth=body.depth,
        height=body.height,
        thickness=body.thickness,
        radius=body.radius,
        diameter=body.diameter,
        radius1=body.radius1,
        radius2=body.radius2,
        radius_major=body.radius_major,
        radius_minor=body.radius_minor,
    )
