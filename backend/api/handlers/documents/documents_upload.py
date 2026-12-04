"""Handler `POST /documents/upload`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

async def documents_upload(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    title: str | None = Form(default=None),
    ingest: bool = Form(default=True),
):
    raw = await file.read()
    result = save_document(
        user_id=user_id,
        filename=file.filename or "document.bin",
        data=raw,
        mime_type=file.content_type,
        title=title,
    )
    if result.get("ok") and ingest and result.get("has_text"):
        doc_data = result.get("data", {})
        doc_id = doc_data.get("id")
        read_res = read_document(user_id=user_id, document_id=str(doc_id))
        full_text = (
            (read_res.get("data", {}).get("text_content") or "")
            if read_res.get("ok")
            else ""
        )
        if full_text and not full_text.startswith("[PDF non lisible"):
            safe_name = doc_data.get("filename") or file.filename or "doc"
            ingest_res = ingest_text(
                user_id=user_id,
                texte=full_text,
                source=f"doc:{safe_name}",
                titre=title or doc_data.get("title"),
                tags=["document", title or doc_data.get("title") or safe_name],
            )
            result["ingestion"] = ingest_res
    return result
