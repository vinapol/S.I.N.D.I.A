"""Handler `POST /perception/run`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_run(body: PerceptionJobBaseRun):
    """Déclenchement manuel : exécute le(s) job(s) immédiatement."""
    return {
        "ok": True,
        "data": perception_engine.tick(),
    }
