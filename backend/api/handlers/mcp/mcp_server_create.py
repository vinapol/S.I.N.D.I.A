"""Handler `POST /mcp/servers`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def mcp_server_create(body: McpServerCreate):
    """Refuse toute création : la commande serait exécutée au sondage."""
    del body
    from mcp_policy import API_MCP_MUTATION_DETAIL

    raise HTTPException(status_code=403, detail=API_MCP_MUTATION_DETAIL)
