"""Handler `GET /cad/mesh/{mesh_id}/file`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def cad_mesh_file_http(request: Request, mesh_id: str):
    """Sert le STL d'une pièce (atelier / meshes) pour le viewer navigateur."""
    import json
    from pathlib import Path

    from tools.cad_tools import _MESH_ID_RE, _contained_file, _meshes_dir, _owner_ok, cad_list_meshes

    uid = current_user(request)
    mid = (mesh_id or "").strip()
    if not _MESH_ID_RE.fullmatch(mid) or "/" in mid or "\\" in mid or ".." in mid:
        raise HTTPException(status_code=404, detail="mesh introuvable")

    listed = cad_list_meshes(user_id=uid)
    stl: Path | None = None
    meta: dict | None = None
    for m in listed.get("meshes") or []:
        if str(m.get("id")) == mid:
            meta = m
            cand = Path(str(m.get("path") or ""))
            if cand.is_file():
                stl = cand
            break
    if stl is None:
        home = Path.home() / ".sindia"
        for folder in (home / "meshes", home / "parts"):
            meta_path = _contained_file(folder, folder / f"{mid}.json")
            if meta_path and meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:
                    meta = None
                if not _owner_ok(meta, uid):
                    raise HTTPException(status_code=403, detail="accès refusé")
            cand = _contained_file(folder, folder / f"{mid}.stl")
            if cand and cand.is_file():
                stl = cand
                break
    elif meta is not None and not _owner_ok(meta, uid):
        raise HTTPException(status_code=403, detail="accès refusé")
    if stl is None or not stl.is_file():
        raise HTTPException(status_code=404, detail="mesh introuvable")
    # Confined under ~/.sindia/{meshes,parts}
    root_meshes = _meshes_dir()
    root_parts = Path.home() / ".sindia" / "parts"
    if (
        _contained_file(root_meshes, stl) is None
        and _contained_file(root_parts, stl) is None
    ):
        raise HTTPException(status_code=404, detail="mesh introuvable")
    return FileResponse(
        path=str(stl),
        media_type="model/stl",
        filename=stl.name,
    )
