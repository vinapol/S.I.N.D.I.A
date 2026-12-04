"""Handler `DELETE /mcp/servers/{name}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def mcp_server_delete(name: str):
    result = mcp_delete(name)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "serveur inconnu"))
    return result
