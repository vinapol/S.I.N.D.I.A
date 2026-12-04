"""Handler `POST /memory/consolidation/stop`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def consolidation_stop_api():
    return consolidation_engine.stop()
