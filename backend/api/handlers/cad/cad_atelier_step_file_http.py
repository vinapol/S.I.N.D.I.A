"""Handler `GET /cad/atelier/part/{part_id}/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def cad_atelier_step_file_http(request: Request, part_id: str):
    """Sert le fichier STEP d'une pièce atelier."""
    from pathlib import Path

    from tools.cad_atelier import _step_path, cad_atelier_export_step, cad_atelier_get

    owned = cad_atelier_get(user_id=current_user(request), part_id=part_id)
    if owned.get("forbidden"):
        raise HTTPException(status_code=403, detail="accès refusé")
    if not owned.get("ok"):
        raise HTTPException(status_code=404, detail=owned.get("error", "introuvable"))

    step = _step_path(part_id)
    if not step.is_file():
        result = cad_atelier_export_step(user_id=current_user(request), part_id=part_id)
        if result.get("forbidden"):
            raise HTTPException(status_code=403, detail="accès refusé")
        if not result.get("ok"):
            raise HTTPException(status_code=404, detail=result.get("error", "STEP introuvable"))
        step = Path(str(result.get("step_path") or step))
    if not step.is_file():
        raise HTTPException(status_code=404, detail="STEP introuvable")
    return FileResponse(
        path=str(step),
        media_type="application/step",
        filename=step.name,
    )
