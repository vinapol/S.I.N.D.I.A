"""Handler `GET /system`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def system_status():
    result = system_snapshot()
    if not result.get("ok"):
        raise HTTPException(status_code=503, detail=result.get("error", "mesures indisponibles"))
    return result
