"""Handler `GET /exploration`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403




def exploration_get_status():
    from exploration import engine as exploration_engine
    return exploration_engine.status()
