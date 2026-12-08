"""Handler `DELETE /cad/mesh/{mesh_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def cad_delete_mesh_http(request: Request, mesh_id: str):
    from tools.cad_tools import cad_delete_mesh

    result = cad_delete_mesh(user_id=current_user(request), mesh_id=mesh_id)
    if result.get("forbidden"):
        raise HTTPException(status_code=403, detail="accès refusé")
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result
