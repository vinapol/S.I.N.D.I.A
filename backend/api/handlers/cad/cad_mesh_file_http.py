"""Handler `GET /cad/mesh/{mesh_id}/file`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_mesh_file_http(mesh_id: str):
    """Sert le STL d'une pièce (atelier / meshes) pour le viewer navigateur."""
    import json
    from pathlib import Path

    from tools.cad_tools import cad_list_meshes

    mid = mesh_id.strip()
    listed = cad_list_meshes()
    stl: Path | None = None
    for m in listed.get("meshes") or []:
        if str(m.get("id")) == mid:
            cand = Path(str(m.get("path") or ""))
            if cand.is_file():
                stl = cand
            break
    if stl is None:
        home = Path.home() / ".sindia"
        for cand in (home / "meshes" / f"{mid}.stl", home / "parts" / f"{mid}.stl"):
            if cand.is_file():
                stl = cand
                break
        meta = home / "meshes" / f"{mid}.json"
        if stl is None and meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                cand = Path(str(data.get("path") or ""))
                if cand.is_file():
                    stl = cand
            except Exception:
                pass
    if stl is None or not stl.is_file():
        raise HTTPException(status_code=404, detail="mesh introuvable")
    return FileResponse(
        path=str(stl),
        media_type="model/stl",
        filename=stl.name,
    )
