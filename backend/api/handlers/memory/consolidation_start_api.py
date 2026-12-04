"""Handler `POST /memory/consolidation/start`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def consolidation_start_api(body: ConsolidationStart | None = None):
    body = body or ConsolidationStart()
    return consolidation_engine.start(
        user_id=body.user_id, interval_s=body.interval_s
    )
