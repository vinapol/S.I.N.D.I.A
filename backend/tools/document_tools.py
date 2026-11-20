"""Tools documents — wrappers déterministes."""

from __future__ import annotations

from memory.documents import list_documents, read_document, save_document


def save_document_text(
    user_id: str,
    content: str,
    title: str | None = None,
    filename: str | None = None,
) -> dict:
    """Sauvegarde un document texte (via chat)."""
    name = filename or f"{(title or 'note').strip() or 'note'}.txt"
    return save_document(
        user_id=user_id,
        filename=name,
        data=(content or "").encode("utf-8"),
        mime_type="text/plain; charset=utf-8",
        title=title,
    )


def read_document_tool(
    user_id: str,
    document_id: str | None = None,
    title: str | None = None,
    query: str | None = None,
) -> dict:
    return read_document(
        user_id=user_id,
        document_id=document_id,
        title=title,
        query=query,
    )


def list_documents_tool(user_id: str) -> dict:
    return list_documents(user_id=user_id)
