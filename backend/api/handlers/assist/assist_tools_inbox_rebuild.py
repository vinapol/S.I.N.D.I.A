"""Handler `POST /assist/tools/inbox/rebuild`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_tools_inbox_rebuild(user_id: str = DEFAULT_USER_ID):
    """Régénère ``tool_requests/PENDING.md`` depuis la file PG."""
    from world.tool_request import rebuild_inbox

    path = rebuild_inbox(user_id=user_id)
    return {"ok": True, "inbox": path}
