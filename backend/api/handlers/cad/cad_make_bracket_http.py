"""Handler `POST /cad/make_bracket`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_make_bracket_http(body: CadMakeBracketBody):
    from tools.cad_tools import cad_make_bracket

    return cad_make_bracket(
        body.user_id,
        name=body.name,
        width=body.width,
        depth=body.depth,
        height=body.height,
        thickness=body.thickness,
    )
