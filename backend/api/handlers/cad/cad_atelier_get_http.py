"""Handler `GET /cad/atelier/part/{part_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def cad_atelier_get_http(request: Request, part_id: str):
    from tools.cad_atelier import cad_atelier_get

    result = cad_atelier_get(user_id=current_user(request), part_id=part_id)
    if result.get("forbidden"):
        raise HTTPException(status_code=403, detail="accès refusé")
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result
