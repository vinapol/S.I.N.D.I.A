from __future__ import annotations

from datetime import datetime

from db import get_connection
from memory.qdrant_store import upsert_fact


def create_memory(
    content: str,
    tags: list[str],
    user_id: str,
    source: str = "user",
    confiance: float = 1.0,
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
) -> dict:
    if not 0.0 <= float(confiance) <= 1.0:
        return {"ok": False, "error": "confiance doit être entre 0.0 et 1.0"}
    conn = get_connection()
    try:
        result = conn.execute(
            """
            INSERT INTO facts (content, tags, user_id, source, confiance, valid_from, valid_until)
            VALUES (%s, %s, %s, %s, %s, COALESCE(%s, CURRENT_TIMESTAMP), %s)
            RETURNING id, content, tags, created_at, user_id,
                      valid_from, valid_until, source, confiance
            """,
            (content, tags, user_id, source, float(confiance), valid_from, valid_until),
        ).fetchone()
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    # Index RAG (best-effort : le fait SQL reste même si Qdrant échoue)
    try:
        upsert_fact(
            fact_id=result["id"],
            content=result["content"],
            user_id=user_id,
            tags=list(result.get("tags") or tags or []),
        )
    except Exception as e:
        return {
            "ok": True,
            "data": result,
            "rag_warning": str(e),
        }

    return {"ok": True, "data": result}
