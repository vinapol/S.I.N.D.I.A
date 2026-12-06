"""Handler `GET /ide/status` — probe backend, sans secrets."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def ide_status():
    from ide.service import get_ide_service

    return get_ide_service().status()
