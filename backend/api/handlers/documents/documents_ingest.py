"""Handler `POST /documents/{document_id}/ingest`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_ingest(document_id: str, user_id: str = DEFAULT_USER_ID):
    doc = read_document(user_id=user_id, document_id=document_id)
    if not doc.get("ok"):
        return doc
    content = doc["data"].get("text_content") or ""
    if not content.strip() or content.startswith("[PDF non lisible"):
        return {"ok": False, "error": "document sans contenu textuel exploitable"}
    source = f"doc:{doc['data'].get('filename') or document_id}"
    return ingest_text(
        user_id=user_id,
        texte=content,
        source=source,
        titre=doc["data"].get("title"),
        tags=["document", doc["data"].get("title", "")],
    )
