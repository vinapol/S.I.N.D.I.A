from __future__ import annotations

from datetime import datetime

from db import get_connection
from memory.conflicts import detect_and_mark, ensure_source
from memory.fact_graph_links import commit_graph_for_fact, ensure_table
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
    *,
    channel: str | None = None,
) -> dict:
    """Graphe d'abord : extract → write graph → fact projection + links.

    ``source`` est fixé par le serveur selon ``channel`` (#45 H3).
    Les valeurs client/LLM sont ignorées hors ``channel=server``.
    """
    if confiance is None:
        confiance = 1.0
    if tags is None:
        tags = []
    if not 0.0 <= float(confiance) <= 1.0:
        return {"ok": False, "error": "confiance doit être entre 0.0 et 1.0"}
    content = (content or "").strip()
    if not content:
        return {"ok": False, "error": "content vide"}

    # #45 — provenance serveur uniquement ; channel requis (pas de None→server)
    try:
        from memory.trust import (
            is_external_source,
            neutralize_authority_markers,
            resolve_fact_source,
        )

        ch = (channel or "").strip()
        if not ch:
            # Fail-closed : sans canal explicite, jamais élever un claim client
            source = resolve_fact_source(channel="user", claimed=source)
        else:
            source = resolve_fact_source(channel=ch, claimed=source)
    except Exception:
        from memory.trust import is_external_source, neutralize_authority_markers

        if channel in {"user_api", "http", "api", "chat", "user"}:
            source = "user"
        elif channel in {"llm", "tool", "assistant"}:
            source = "llm"
        elif not source:
            source = "user"

    # H3 — contenus externes : neutraliser les marqueurs d'autorité avant stockage
    try:
        if is_external_source(source, tags):
            content = neutralize_authority_markers(content).strip()
            if not content:
                return {"ok": False, "error": "content vide après neutralisation"}
            # Garantir un tag explicite de non-fiabilité
            tagset = {str(t).casefold() for t in tags}
            if "external" not in tagset and "untrusted" not in tagset:
                tags = list(tags) + ["external"]
    except Exception:
        pass

    conn = get_connection()
    candidats: list[dict] = []
    graph_commit: dict = {}
    try:
        ensure_table(conn)
        result = conn.execute(
            """
            INSERT INTO facts (content, tags, user_id, source, confiance, valid_from, valid_until)
            VALUES (%s, %s, %s, %s, %s, COALESCE(%s, CURRENT_TIMESTAMP), %s)
            RETURNING id, content, tags, created_at, user_id,
                      valid_from, valid_until, source, confiance
            """,
            (content, tags, user_id, source, float(confiance), valid_from, valid_until),
        ).fetchone()
        fact_id = str(result["id"])

        ensure_source(conn, source)
        try:
            rivals = detect_and_mark(
                conn, user_id, content, fact_id, source=source
            )
        except Exception:
            rivals = []

        # 1) Graphe d'abord + ancrage obligatoire
        graph_commit = commit_graph_for_fact(
            conn,
            user_id=user_id,
            fact_id=fact_id,
            content=content,
            source=source,
            tags=list(tags or []),
            via="extract",
            write_graph=True,
        )
        if not graph_commit.get("ok"):
            conn.rollback()
            return {
                "ok": False,
                "error": graph_commit.get("error")
                or "fait non ancré au graphe",
            }

        # 2) File HITL pour ambiguïtés / revue (en plus de l'écriture graphe)
        try:
            candidats = propose_candidates(
                conn,
                user_id,
                fact_id,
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

    # Index RAG (best-effort)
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
            "graph_links": graph_commit.get("links"),
            "graph_written": graph_commit.get("written"),
        }

    out = {
        "ok": True,
        "data": result,
        "graph_links": graph_commit.get("links"),
        "graph_written": graph_commit.get("written"),
    }
    if rivals:
        out["conflits"] = [str(r["id"]) for r in rivals]
    if candidats:
        out["candidats"] = [c["id"] for c in candidats]
    return out
