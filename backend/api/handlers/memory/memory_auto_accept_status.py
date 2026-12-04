"""Handler `GET /memory/auto-accept`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_auto_accept_status():
    """Kill switch + seuils d'auto-accept."""
    from memory import auto_accept

    return auto_accept.status()
