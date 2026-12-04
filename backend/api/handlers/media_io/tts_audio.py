"""Handler `GET /tts/audio/{filename}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def tts_audio(filename: str):
    from voice.tts import media_type_for

    path = resolve_audio_path(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="audio introuvable")
    return FileResponse(
        path=TTS_OUTPUT_DIR / filename,
        media_type=media_type_for(filename),
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
