"""CRUD UI mémoire — faits SQL + sync Qdrant best-effort."""

from __future__ import annotations

from datetime import datetime

from db import get_connection
from memory.qdrant_store import delete_fact, upsert_fact


def _iso(row: dict) -> dict:
    out = dict(row)
    out["id"] = str(out["id"])
    for key in ("created_at", "updated_at", "valid_from", "valid_until"):
        if out.get(key) is not None and hasattr(out[key], "isoformat"):
            out[key] = out[key].isoformat()
    out["tags"] = list(out.get("tags") or [])
    out["conflit"] = bool(out.get("conflit"))
    return out


def list_facts(
    user_id: str,
    limit: int = 200,
    include_expired: bool = False,
    conflit: bool | None = None,
    provenance: str | None = None,
    q: str | None = None,
    sort: str = "recent",
) -> dict:
    """Liste les faits, annotés `provenance`, filtrables / triables.

    provenance : user|code|machine|web|doc|causal|… ou moi/all
    sort : recent (défaut) | confidence
    """
    from world.state import annotate_provenances

    conn = get_connection()
    try:
        filtre_vivant = (
            ""
            if include_expired
            else """
              AND valid_from <= CURRENT_TIMESTAMP
              AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
            """
        )
        filtre_conflit = " AND conflit" if conflit else ""
        # Plus large si on filtre côté app (sinon on rate des « moi »)
        fetch_limit = max(limit, 500) if (provenance or q) else limit
        rows = conn.execute(
            f"""
            SELECT id, content, tags, created_at, updated_at, user_id,
                   valid_from, valid_until, source, confiance, conflit
            FROM facts WHERE user_id = %s{filtre_vivant}{filtre_conflit}
            ORDER BY updated_at DESC NULLS LAST, created_at DESC
            LIMIT %s
            """,
            (user_id, fetch_limit),
        ).fetchall()
        data = annotate_provenances([_iso(r) for r in rows])

        want = (provenance or "").strip().casefold()
        if want in {"moi", "me", "perso", "personnel"}:
            want = "user"
        if want and want not in {"", "all", "tout", "*"}:
            data = [r for r in data if str(r.get("provenance") or "") == want]

        query = (q or "").strip().casefold()
        if query:
            data = [
                r
                for r in data
                if query in str(r.get("content") or "").casefold()
                or query in str(r.get("source") or "").casefold()
                or any(query in str(t).casefold() for t in (r.get("tags") or []))
            ]

        if (sort or "recent").casefold() in {"confidence", "confiance", "conf"}:
            data.sort(
                key=lambda r: (
                    -float(r.get("confiance") or 0.0),
                    str(r.get("updated_at") or r.get("created_at") or ""),
                )
            )
        else:
            data.sort(
                key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""),
                reverse=True,
            )

        return {"ok": True, "data": data[:limit], "count": len(data[:limit])}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def update_fact(
    user_id: str,
    fact_id: str,
    content: str,
    tags: list[str] | None = None,
    valid_until: datetime | None = None,
    confiance: float | None = None,
) -> dict:
    content = (content or "").strip()
    if not content:
        return {"ok": False, "error": "content requis"}
    if confiance is not None and not 0.0 <= float(confiance) <= 1.0:
        return {"ok": False, "error": "confiance doit être entre 0.0 et 1.0"}
    conn = get_connection()
    try:
        set_valid = "valid_until = %s," if valid_until is not None else ""
        set_conf = "confiance = %s," if confiance is not None else ""
        params: list = [content, tags]
        if valid_until is not None:
            params.append(valid_until)
        if confiance is not None:
            params.append(float(confiance))
        params.extend([user_id, fact_id])
        row = conn.execute(
            f"""
            UPDATE facts
            SET content = %s,
                tags = COALESCE(%s, tags),
                {set_valid}{set_conf}
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id = %s
            RETURNING id, content, tags, created_at, updated_at, user_id,
                      valid_from, valid_until, source, confiance
            """,
            tuple(params),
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
