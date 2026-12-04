"""Handler `POST /mcp/servers`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def mcp_server_create(body: McpServerCreate):
    result = mcp_save(
        body.name,
        body.commande,
        body.env,
        body.timeout,
        url=body.url,
        headers=body.headers or None,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "serveur refusé"))
    return result
