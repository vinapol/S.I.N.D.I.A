"""Handler `PATCH /tools/{name}`."""
from __future__ import annotations

from fastapi import HTTPException

from api._deps import *  # noqa: F403


def tools_toggle(name: str, body: ToolToggle):
    out = set_enabled(name, body.enabled)
    if not out.get("ok"):
        raise HTTPException(status_code=404, detail=out.get("error") or "outil inconnu")
    return out
