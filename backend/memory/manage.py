"""CRUD UI mémoire — faits SQL + sync Qdrant best-effort."""

from __future__ import annotations

from db import get_connection
from memory.qdrant_store import delete_fact, upsert_fact


def _iso(row: dict) -> dict:
    out = dict(row)
    out["id"] = str(out["id"])
    if out.get("created_at") is not None and hasattr(out["created_at"], "isoformat"):
        out["created_at"] = out["created_at"].isoformat()
    if out.get("updated_at") is not None and hasattr(out["updated_at"], "isoformat"):
        out["updated_at"] = out["updated_at"].isoformat()
    out["tags"] = list(out.get("tags") or [])
    return out


def list_facts(user_id: str, limit: int = 200) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, content, tags, created_at, updated_at, user_id
            FROM facts WHERE user_id = %s
            ORDER BY updated_at DESC NULLS LAST, created_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()
        return {"ok": True, "data": [_iso(r) for r in rows]}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def update_fact(
    user_id: str,
    fact_id: str,
    content: str,
    tags: list[str] | None = None,
) -> dict:
    content = (content or "").strip()
    if not content:
        return {"ok": False, "error": "content requis"}
    conn = get_connection()
    try:
        row = conn.execute(
            """
            UPDATE facts
            SET content = %s,
                tags = COALESCE(%s, tags),
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id = %s
            RETURNING id, content, tags, created_at, updated_at, user_id
            """,
            (content, tags, user_id, fact_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "fait introuvable"}
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    data = _iso(row)
    try:
        upsert_fact(
            fact_id=data["id"],
            content=data["content"],
            user_id=user_id,
            tags=data["tags"],
        )
    except Exception as e:
        return {"ok": True, "data": data, "rag_warning": str(e)}
    return {"ok": True, "data": data}


def delete_fact_row(user_id: str, fact_id: str) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            "DELETE FROM facts WHERE user_id = %s AND id = %s RETURNING id",
            (user_id, fact_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "fait introuvable"}
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
    delete_fact(fact_id)
    return {"ok": True, "id": str(fact_id)}
