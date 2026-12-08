"""Handler `POST /cad/make_box`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_make_box_http(request: Request, body: CadMakeBoxBody):
    from tools.cad_tools import cad_make_box

    return cad_make_box(
        current_user(request),
        name=body.name,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
    )
