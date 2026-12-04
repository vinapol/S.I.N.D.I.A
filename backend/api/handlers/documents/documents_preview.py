"""Handler `GET /documents/{document_id}/preview`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_preview(document_id: str, user_id: str = DEFAULT_USER_ID):
    """Aperçu structuré (pptx → slides texte ; sinon métadonnées)."""
    resolved = resolve_document_path(user_id=user_id, document_id=document_id)
    if not resolved.get("ok"):
        raise HTTPException(status_code=404, detail=resolved.get("error", "introuvable"))
    name = str(resolved.get("filename") or "").casefold()
    path = resolved["path"]
    if name.endswith((".pptx", ".ppt")):
        from pathlib import Path

        from documents.pptx_preview import preview_pptx_bytes

        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        out = preview_pptx_bytes(data)
        out["document_id"] = document_id
        out["filename"] = resolved.get("filename")
        return out
    return {
        "ok": True,
        "kind": "file",
        "document_id": document_id,
        "filename": resolved.get("filename"),
        "mime_type": resolved.get("mime_type"),
        "hint": "Utilise /documents/{id} pour le texte MD/HTML.",
    }
