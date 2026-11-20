from db import get_connection
from memory.qdrant_store import upsert_fact


def create_memory(content: str, tags: list[str], user_id: str) -> dict:
    conn = get_connection()
    try:
        result = conn.execute(
            """
            INSERT INTO facts (content, tags, user_id)
            VALUES (%s, %s, %s)
            RETURNING id, content, tags, created_at, user_id
            """,
            (content, tags, user_id),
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
