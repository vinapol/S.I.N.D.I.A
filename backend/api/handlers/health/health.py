"""Handler `GET /health`."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def health():
    from auth.config import AUTH_ENABLED

    return {
        "status": "ok",
        "project": "sindia",
        "auth_enabled": AUTH_ENABLED,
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
