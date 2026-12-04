"""Handler `POST /mcp/servers/{name}/index`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def mcp_server_index(name: str, user_id: str = DEFAULT_USER_ID):
    """Probe + cartographie graphe d'outils / triggers lecture."""
    from world.mcp_catalog import index_mcp_server

    result = index_mcp_server(name, user_id=user_id)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("error", "index MCP impossible"))
    return result
