"""Handler `POST /assist/tools/explore`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_tools_explore(body: ToolExploreBody):
    """Web → file tool_requests (HITL), sans écriture graphe."""
    from world.tool_explore import explore_tool_needs
    from world.tool_request import rebuild_inbox

    out = explore_tool_needs(
        body.user_id,
        queries=body.queries,
        max_propose=max(1, min(int(body.max_propose or 6), 8)),
        dry_run=bool(body.dry_run),
    )
    if not body.dry_run:
        try:
            out["inbox"] = rebuild_inbox(user_id=body.user_id)
        except Exception:
            pass
    return out
