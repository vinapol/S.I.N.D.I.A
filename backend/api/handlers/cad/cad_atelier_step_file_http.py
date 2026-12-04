"""Handler `GET /cad/atelier/part/{part_id}/step`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def cad_atelier_step_file_http(part_id: str):
    """Sert le fichier STEP d'une pièce atelier."""
    from pathlib import Path

    from tools.cad_atelier import cad_atelier_export_step, _step_path

    step = _step_path(part_id)
    if not step.is_file():
        result = cad_atelier_export_step(part_id=part_id)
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
