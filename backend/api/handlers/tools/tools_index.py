"""Handler `GET /tools/index`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def tools_index(
    user_id: str = DEFAULT_USER_ID,
    kind: str | None = None,
    read_safe_only: bool = False,
):
    """Index unifié natif + MCP (chaque outil callable seul, hors workflow)."""
    from world.tool_index import build_tool_index, list_standalone_tools

    if kind or read_safe_only:
        tools = list_standalone_tools(
            user_id, kind=kind or None, read_safe_only=read_safe_only
        )
        return {
            "ok": True,
            "user_id": user_id,
            "count": len(tools),
            "tools": tools,
        }
    return build_tool_index(user_id)
