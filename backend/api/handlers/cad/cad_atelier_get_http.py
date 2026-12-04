"""Handler `GET /cad/atelier/part/{part_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_atelier_get_http(part_id: str):
    from tools.cad_atelier import cad_atelier_get

    result = cad_atelier_get(part_id=part_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result
