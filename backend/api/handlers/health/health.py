"""Handler `GET /health` — F5 : public = status seul sous auth."""
from __future__ import annotations

from fastapi import Request

from api._deps import *  # noqa: F403


def health(request: Request):
    """Sans jeton sous ``AUTH_ENABLED`` : ``status`` uniquement."""
    from auth.bind_user import peek_bound_user
    from auth.config import AUTH_ENABLED
    from world.tool_index import get_boot_state

    public = {"status": "ok"}
    if AUTH_ENABLED and not peek_bound_user():
        return public

    return {
        **public,
        "project": "sindia",
        "auth_enabled": AUTH_ENABLED,
        "tool_index": get_boot_state(),
        "layers": [
            "input",
            "determinism",
            "tools",
            "memory",
            "documents",
            "presence",
            "session",
            "auth",
        ],
    }
