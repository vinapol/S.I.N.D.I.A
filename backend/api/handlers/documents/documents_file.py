"""Handler `GET /documents/{document_id}/file` — binaire original (PDF, xlsx…)."""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from api._deps import *  # noqa: F403


def documents_file(document_id: str, request: Request):
    """Sert le fichier du propriétaire du jeton, en pièce jointe (pas d'inline)."""
    from auth.bind_user import current_user
    from memory.documents import resolve_document_path

    user_id = current_user(request)
    resolved = resolve_document_path(user_id=user_id, document_id=document_id)
    if not resolved.get("ok"):
        raise HTTPException(
            status_code=404, detail=resolved.get("error") or "document introuvable"
        )
    path = Path(str(resolved["path"]))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="fichier absent sur disque")

    filename = Path(str(resolved.get("filename") or path.name)).name
    # Jamais le MIME d'origine : un .html / .svg uploadé ne doit pas s'exécuter.
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=filename or "document",
        content_disposition_type="attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
