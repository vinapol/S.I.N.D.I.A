"""Sauvegarde / lecture / liste de documents (disque + Postgres)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

from db import get_connection
from memory.qdrant_store import delete_fact, upsert_fact

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND_ROOT / ".env", override=True)


def _media_root() -> Path:
    raw = os.getenv("MEDIA_PATH", "data/media").strip() or "data/media"
    path = Path(raw)
    if not path.is_absolute():
        path = _BACKEND_ROOT / path
    return path.resolve()


MEDIA_ROOT = _media_root()
DOCS_ROOT = MEDIA_ROOT / "documents"

_SAFE_NAME = re.compile(r"[^a-zA-Z0-9._\-]+")


def _safe_filename(name: str) -> str:
    base = Path(name).name.strip() or "document"
    return _SAFE_NAME.sub("_", base)[:180]


def _extract_text(data: bytes, filename: str, mime: str | None) -> str:
    lower = filename.casefold()
    mime = (mime or "").casefold()

    if lower.endswith((".txt", ".md", ".csv", ".json", ".py", ".mdx")) or mime.startswith(
        "text/"
    ):
        for enc in ("utf-8", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")

    if lower.endswith(".pdf") or mime == "application/pdf":
        try:
            from io import BytesIO

            from pypdf import PdfReader

            reader = PdfReader(BytesIO(data))
            parts = [(p.extract_text() or "") for p in reader.pages]
            return "\n".join(parts).strip()
        except Exception as e:
            return f"[PDF non lisible: {e}]"

    return ""


def save_document(
    user_id: str,
    filename: str,
    data: bytes,
    mime_type: str | None = None,
    title: str | None = None,
) -> dict:
    if not data:
        return {"ok": False, "error": "fichier vide"}

    doc_id = uuid4()
    safe = _safe_filename(filename)
    title = (title or Path(filename).stem or safe).strip()
    user_dir = DOCS_ROOT / user_id
    user_dir.mkdir(parents=True, exist_ok=True)
    storage = user_dir / f"{doc_id}_{safe}"
    storage.write_bytes(data)

    text = _extract_text(data, filename, mime_type)
    rel_path = str(storage.relative_to(MEDIA_ROOT))

    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO documents
              (id, user_id, title, filename, mime_type, storage_path, text_content, byte_size)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, user_id, title, filename, mime_type, byte_size, created_at
            """,
            (
                str(doc_id),
                user_id,
                title,
                safe,
                mime_type,
                rel_path,
                text or None,
                len(data),
            ),
        ).fetchone()
        conn.commit()
    except Exception as e:
        conn.rollback()
        try:
            storage.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    # Index RAG (extrait) pour pouvoir retrouver le doc par sémantique
    if text and text.strip() and not text.startswith("[PDF non lisible"):
        excerpt = text.strip()[:4000]
        try:
            upsert_fact(
                fact_id=doc_id,
                content=f"[document:{title}] {excerpt}",
                user_id=user_id,
                tags=["document", title.casefold()],
            )
        except Exception as e:
            return {
                "ok": True,
                "data": dict(row),
                "text_preview": (text or "")[:500],
                "rag_warning": str(e),
            }

    return {
        "ok": True,
        "data": dict(row),
        "text_preview": (text or "")[:500],
        "has_text": bool(text and text.strip()),
    }


def list_documents(user_id: str) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, title, filename, mime_type, byte_size, created_at,
                   (text_content IS NOT NULL AND length(text_content) > 0) AS has_text
            FROM documents
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT 100
            """,
            (user_id,),
        ).fetchall()
        data = []
        for r in rows:
            item = dict(r)
            item["id"] = str(item["id"])
            if item.get("created_at") is not None:
                item["created_at"] = item["created_at"].isoformat()
            data.append(item)
        return {"ok": True, "data": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def read_document(
    user_id: str,
    document_id: str | None = None,
    title: str | None = None,
    query: str | None = None,
) -> dict:
    conn = get_connection()
    try:
        row = None
        if document_id:
            row = conn.execute(
                """
                SELECT id, title, filename, mime_type, storage_path, text_content, byte_size, created_at
                FROM documents WHERE user_id = %s AND id = %s
                """,
                (user_id, document_id),
            ).fetchone()
        elif title or query:
            needle = f"%{(title or query or '').strip()}%"
            row = conn.execute(
                """
                SELECT id, title, filename, mime_type, storage_path, text_content, byte_size, created_at
                FROM documents
                WHERE user_id = %s AND (title ILIKE %s OR filename ILIKE %s)
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (user_id, needle, needle),
            ).fetchone()
        else:
            return {"ok": False, "error": "document_id, title ou query requis"}

        if not row:
            return {"ok": False, "error": "document introuvable"}

        data = dict(row)
        text = data.pop("text_content") or ""
        # Si pas de texte en base, relecture fichier
        if not text.strip():
            path = MEDIA_ROOT / data["storage_path"]
            if path.is_file():
                text = _extract_text(path.read_bytes(), data["filename"], data.get("mime_type"))

        doc_id = str(data["id"])
        mime = data.get("mime_type") or ""
        return {
            "ok": True,
            "data": {
                "id": doc_id,
                "title": data["title"],
                "filename": data["filename"],
                "mime_type": mime,
                "byte_size": data.get("byte_size"),
                "created_at": (
                    data["created_at"].isoformat()
                    if hasattr(data.get("created_at"), "isoformat")
                    else data.get("created_at")
                ),
                "text": text[:12000],
                "text_length": len(text),
                "file_url": f"/documents/{doc_id}/file",
                "can_preview": _can_preview(data["filename"], mime),
            },
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _can_preview(filename: str, mime: str | None) -> bool:
    lower = filename.casefold()
    mime = (mime or "").casefold()
    if mime.startswith(("text/", "image/")) or mime == "application/pdf":
        return True
    return lower.endswith(
        (".txt", ".md", ".csv", ".json", ".py", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif")
    )


def resolve_document_path(user_id: str, document_id: str) -> dict:
    """Chemin disque + mime pour servir le fichier original."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, filename, mime_type, storage_path
            FROM documents WHERE user_id = %s AND id = %s
            """,
            (user_id, document_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "document introuvable"}
        path = MEDIA_ROOT / row["storage_path"]
        if not path.is_file():
            return {"ok": False, "error": "fichier absent sur disque"}
        return {
            "ok": True,
            "path": path,
            "filename": row["filename"],
            "mime_type": row["mime_type"] or "application/octet-stream",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def delete_document(user_id: str, document_id: str) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, storage_path FROM documents
            WHERE user_id = %s AND id = %s
            """,
            (user_id, document_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "document introuvable"}

        path = MEDIA_ROOT / row["storage_path"]
        conn.execute(
            "DELETE FROM documents WHERE user_id = %s AND id = %s",
            (user_id, document_id),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    delete_fact(document_id)
    return {"ok": True, "id": document_id}
