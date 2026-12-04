"""Handler `POST /stt`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

async def stt_upload(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    language: str | None = Form(default=None),
):
    """Speech-to-text : upload audio → Whisper isolé (API HTTP ou CLI).

    Le travail tourne dans ``tools.stt_job`` (subprocess) : un abort natif
    (`free(): corrupted unsorted chunks`) ne tue pas uvicorn.
    """
    import tempfile
    from pathlib import Path

    from tools.speech_stt import whisper_speech

    suffix = Path(file.filename or "audio.webm").suffix or ".webm"
    if suffix.casefold() not in {
        ".wav",
        ".mp3",
        ".m4a",
        ".ogg",
        ".flac",
        ".webm",
        ".mp4",
    }:
        suffix = ".webm"
    raw = await file.read()
    if not raw:
        return {"ok": False, "error": "audio vide"}
    tmp = Path(tempfile.mkdtemp(prefix="sindia-stt-")) / f"clip{suffix}"
    try:
        tmp.write_bytes(raw)
        try:
            return whisper_speech(
                user_id=user_id, path=str(tmp), language=language
            )
        except Exception as exc:
            # Exceptions Python seulement — un SIGABRT worker est déjà capturé
            # comme {ok:False} via le wrapper isolé.
            return {"ok": False, "error": f"stt failed: {exc}"}
    finally:
        try:
            tmp.unlink(missing_ok=True)
            tmp.parent.rmdir()
        except OSError:
            pass
