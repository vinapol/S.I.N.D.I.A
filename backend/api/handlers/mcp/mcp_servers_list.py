"""Handler `GET /mcp/servers`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def mcp_servers_list():
    return {
        "ok": True,
        "servers": mcp_servers(),
        "défaut_timeout_s": DEFAULT_TIMEOUT,
    }
