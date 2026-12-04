"""Handler `DELETE /cad/mesh/{mesh_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_delete_mesh_http(mesh_id: str):
    from tools.cad_tools import cad_delete_mesh

    result = cad_delete_mesh(mesh_id=mesh_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result
