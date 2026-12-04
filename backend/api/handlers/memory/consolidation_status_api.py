"""Handler `GET /memory/consolidation`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def consolidation_status_api():
    return consolidation_engine.status()
