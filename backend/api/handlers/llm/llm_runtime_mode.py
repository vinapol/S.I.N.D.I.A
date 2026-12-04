"""Handler `POST /llm/runtime/mode`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def llm_runtime_mode(body: LlmModeBody):
    from input.ollama_runtime import ensure_mode

    mode = (body.mode or "chat").strip().casefold()
    if mode not in {"chat", "code"}:
        raise HTTPException(status_code=400, detail="mode doit être chat|code")
    return ensure_mode(mode, warm=bool(body.warm))  # type: ignore[arg-type]
