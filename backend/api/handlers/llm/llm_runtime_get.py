"""Handler `GET /llm/runtime`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def llm_runtime_get():
    from input.ollama_runtime import runtime_status

    return runtime_status()
