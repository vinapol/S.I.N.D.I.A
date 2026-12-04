"""Handler `GET /world/phys/scenes`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403









def phys_scenes_api():
    from world.phys_state import list_scenes

    return {"ok": True, "scenes": list_scenes()}
