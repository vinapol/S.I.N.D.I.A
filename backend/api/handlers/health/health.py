"""Handler `GET /health`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def health():
    from auth.config import AUTH_ENABLED
    from world.tool_index import get_boot_state

    return {
        "status": "ok",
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
