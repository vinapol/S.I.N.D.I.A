"""Handler `GET /documents/{document_id}/file` — binaire original (PDF, xlsx…)."""
from __future__ import annotations

from mimetypes import guess_type
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

from api._deps import *  # noqa: F403


def documents_file(document_id: str, user_id: str = DEFAULT_USER_ID):
    from memory.documents import resolve_document_path

    resolved = resolve_document_path(user_id=user_id, document_id=document_id)
    if not resolved.get("ok"):
        raise HTTPException(
            status_code=404, detail=resolved.get("error") or "document introuvable"
        )
    path = Path(str(resolved["path"]))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="fichier absent sur disque")

    filename = str(resolved.get("filename") or path.name)
    mime = str(resolved.get("mime_type") or "").strip()
    if not mime:
        guessed, _ = guess_type(filename)
        mime = guessed or "application/octet-stream"

    return FileResponse(
        path,
        media_type=mime,
        filename=filename,
        content_disposition_type="inline",
    )
