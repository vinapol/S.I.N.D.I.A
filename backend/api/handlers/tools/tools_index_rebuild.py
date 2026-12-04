"""Handler `POST /tools/index/rebuild`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def tools_index_rebuild(user_id: str = DEFAULT_USER_ID, probe_mcp: bool = False):
    """Reconstruit l'index ; optionnellement re-probe les serveurs MCP."""
    from world.tool_index import build_tool_index, index_configured_mcp_servers

    mcp = index_configured_mcp_servers(user_id, probe=probe_mcp)
    idx = build_tool_index(user_id)
    return {"ok": bool(mcp.get("ok")) and bool(idx.get("ok")), "mcp": mcp, "index": idx}
