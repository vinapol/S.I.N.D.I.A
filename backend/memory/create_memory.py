from __future__ import annotations

from datetime import datetime

from db import get_connection
from memory.conflicts import detect_and_mark, ensure_source
from memory.qdrant_store import upsert_fact
from memory.relations_candidates import propose_candidates


def create_memory(
    content: str,
    tags: list[str],
    user_id: str,
    source: str = "user",
    confiance: float = 1.0,
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
) -> dict:
    if confiance is None:
        confiance = 1.0
    if not source:
        source = "user"
    if tags is None:
        tags = []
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
        # Phase 2 : source tracée + détection de conflit (les deux coexistent)
        ensure_source(conn, source)
        try:
            rivals = detect_and_mark(conn, user_id, content, str(result["id"]))
        except Exception:
            rivals = []
        # Auto-alimentation : relations candidates en file de validation
        try:
            candidats = propose_candidates(
                conn,
                user_id,
                str(result["id"]),
                content,
                source,
                tags=list(tags or []),
            )
        except Exception:
            candidats = []
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    # Phase 13 — auto-accept post-commit (connexions propres)
    auto_ids: list[str] = []
    if candidats:
        try:
            from memory.auto_accept import try_auto_accept_relation

            for c in candidats:
                ar = try_auto_accept_relation(user_id, c["id"])
                if ar.get("accepted"):
                    auto_ids.append(c["id"])
        except Exception:
            pass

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
            "conflits": [str(r["id"]) for r in rivals],
            "candidats": [c["id"] for c in candidats],
            "auto_accepted": auto_ids,
        }

    out = {"ok": True, "data": result}
    if rivals:
        out["conflits"] = [str(r["id"]) for r in rivals]
    if candidats:
        out["candidats"] = [c["id"] for c in candidats]
    if auto_ids:
        out["auto_accepted"] = auto_ids
    return out
