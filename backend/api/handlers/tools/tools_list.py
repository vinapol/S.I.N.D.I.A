"""Handler `GET /tools`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def tools_list():
    return {"ok": True, "tools": tool_catalog()}
