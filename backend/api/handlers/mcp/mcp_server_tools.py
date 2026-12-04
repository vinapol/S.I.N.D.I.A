"""Handler `GET /mcp/servers/{name}/tools`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def mcp_server_tools(name: str):
    result = mcp_probe(name)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("error", "MCP indisponible"))
    return result
