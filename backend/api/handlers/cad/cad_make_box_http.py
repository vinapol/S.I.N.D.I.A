"""Handler `POST /cad/make_box`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_make_box_http(body: CadMakeBoxBody):
    from tools.cad_tools import cad_make_box

    return cad_make_box(
        body.user_id,
        name=body.name,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
    )
