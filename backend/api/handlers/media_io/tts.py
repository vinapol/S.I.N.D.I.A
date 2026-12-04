"""Handler `POST /tts`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def tts(body: TTSRequest):
    return speak(body.text, voice=body.voice)
