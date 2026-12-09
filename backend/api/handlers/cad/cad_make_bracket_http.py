"""Handler `POST /cad/make_bracket`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_make_bracket_http(request: Request, body: CadMakeBracketBody):
    from tools.cad_tools import cad_make_bracket

    return cad_make_bracket(
        current_user(request),
        name=body.name,
        width=body.width,
        depth=body.depth,
        height=body.height,
        thickness=body.thickness,
    )
