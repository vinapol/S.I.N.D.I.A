"""Handler `POST /cad/atelier/consigne`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user

def cad_atelier_consigne_http(request: Request, body: CadAtelierConsigneBody):
    """Interprétation LLM d'une consigne CAD + exécution (hors fast_path)."""
    from tools.cad_consigne import run_cad_consigne

    result = run_cad_consigne(
        body.message,
        user_id=current_user(request),
        part_id=body.part_id,
        face=body.face,
        name=body.name,
    )
    if not result.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error") or result.get("reply") or "échec consigne",
        )
    return result
