"""Ancrage faits mémoire ↔ graphe (source de vérité)."""

from __future__ import annotations

import re
from typing import Any

from core.relations_ops import add_pair
from core.relations_store import add_instance, add_subset, norm_symbol
from db import get_connection
from memory.relations_candidates import extract_candidates

_WORD_RE = re.compile(r"[a-z0-9àâäéèêëïîôùûüç_]{3,}", re.IGNORECASE)


def ensure_table(conn=None) -> None:
    """CREATE IF NOT EXISTS (idempotent — utile hors migrate manuelle)."""
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fact_graph_links (
                fact_id UUID NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                gauche TEXT NOT NULL DEFAULT '',
                rel TEXT NOT NULL DEFAULT '',
                droite TEXT NOT NULL DEFAULT '',
                via TEXT NOT NULL DEFAULT 'extract',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (fact_id, kind, gauche, rel, droite)
            )
            """
        )
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def upsert_link(
    conn,
    *,
    fact_id: str,
    user_id: str,
    kind: str,
    gauche: str = "",
    rel: str = "",
    droite: str = "",
    via: str = "extract",
) -> bool:
    g = norm_symbol(gauche) if gauche else ""
    r = norm_symbol(rel) if rel else ""
    d = norm_symbol(droite) if droite else ""
    k = (kind or "").strip().casefold()
    if k not in {"subset", "instance", "pair", "symbol"}:
        return False
    if k == "symbol" and not g:
        return False
    if k != "symbol" and not (g and d):
        return False
    try:
        conn.execute(
            """
            INSERT INTO fact_graph_links
                (fact_id, user_id, kind, gauche, rel, droite, via)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (fact_id, kind, gauche, rel, droite)
            DO UPDATE SET via = EXCLUDED.via
            """,
            (fact_id, user_id, k, g, r, d, via),
        )
        return True
    except Exception:
        return False


def fact_ids_with_links(user_id: str, fact_ids: list[str]) -> set[str]:
    """Sous-ensemble des fact_ids qui ont ≥1 ancrage graphe."""
    ids = [str(f) for f in fact_ids if f]
    if not ids:
        return set()
    conn = get_connection()
    try:
        ensure_table(conn)
        rows = conn.execute(
            """
            SELECT DISTINCT fact_id::text AS fid
            FROM fact_graph_links
            WHERE user_id = %s AND fact_id::text = ANY(%s)
              AND kind IN ('instance', 'pair', 'subset')
            """,
            (user_id, ids),
        ).fetchall()
        out: set[str] = set()
        for r in rows or []:
            fid = r["fid"] if isinstance(r, dict) else r[0]
            if fid:
                out.add(str(fid))
        return out
    except Exception:
        return set()
    finally:
        conn.close()


def count_ungrounded(user_id: str) -> int:
    conn = get_connection()
    try:
        ensure_table(conn)
        row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM facts f
            WHERE f.user_id = %s
              AND NOT EXISTS (
                SELECT 1 FROM fact_graph_links l WHERE l.fact_id = f.id
              )
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return 0
        return int(row["n"] if isinstance(row, dict) else row[0])
    except Exception:
        return 0
    finally:
        conn.close()


def links_by_via(user_id: str) -> dict[str, int]:
    conn = get_connection()
    try:
        ensure_table(conn)
        rows = conn.execute(
            """
            SELECT via, COUNT(*) AS n FROM fact_graph_links
            WHERE user_id = %s GROUP BY via
            """,
            (user_id,),
        ).fetchall()
        out: dict[str, int] = {}
        for r in rows or []:
            r = dict(r) if not isinstance(r, dict) else r
            out[str(r.get("via") or "?")] = int(r.get("n") or 0)
        return out
    except Exception:
        return {}
    finally:
        conn.close()


def fallback_symbol(content: str) -> str | None:
    """Symbole d'ancrage sans inventer de relation métier."""
    text = (content or "").strip()
    if not text:
        return None
    # Première « signature » sujet si possible
    try:
        from memory.conflicts import signature

        sig = signature(text)
        if sig and sig.get("sujet"):
            s = norm_symbol(str(sig["sujet"]))
            if s and len(s) >= 2:
                return s
    except Exception:
        pass
    words = _WORD_RE.findall(text.casefold())
    stop = {
        "les",
        "des",
        "une",
        "que",
        "qui",
        "dans",
        "pour",
        "avec",
        "sur",
        "pas",
        "est",
        "sont",
        "note",
        "retiens",
        "souviens",
    }
    for w in words:
        n = norm_symbol(w)
        if n and n not in stop and len(n) >= 3:
            return n
    # Dernier recours : préfixe hash court du contenu
    import hashlib

    h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return f"fait_{h}"


def write_candidate_to_graph(
    user_id: str,
    cand: dict[str, Any],
    *,
    media_uri: str | None = None,
    obs_id: str | None = None,
) -> dict[str, Any]:
    """Écrit subset/instance/pair dans le graphe (sans HITL)."""
    kind = (cand.get("kind") or "").strip().casefold()
    if kind == "subset":
        return add_subset(user_id, cand.get("gauche") or "", cand.get("droite") or "")
    if kind == "instance":
        return add_instance(
            user_id,
            cand.get("gauche") or "",
            cand.get("droite") or "",
            media_uri=media_uri,
            obs_id=obs_id,
        )
    if kind == "pair":
        return add_pair(
            user_id,
            cand.get("rel") or "",
            cand.get("gauche") or "",
            cand.get("droite") or "",
        )
    return {"ok": False, "error": f"kind inconnu: {kind}"}


def commit_graph_for_fact(
    conn,
    *,
    user_id: str,
    fact_id: str,
    content: str,
    source: str = "user",
    tags: list[str] | None = None,
    via: str = "extract",
    write_graph: bool = True,
) -> dict[str, Any]:
    """Extract → write graph → fact_graph_links. Garantit ≥1 link."""
    from memory.relations_candidates import media_from_tags

    ensure_table(conn)
    media_uri, obs_id = media_from_tags(tags)
    written: list[dict[str, Any]] = []
    links = 0

    # I4 — symboles 1 lettre seulement pour saisie user directe ; sinon min_len=2.
    _src = (source or "").strip().casefold()
    _min_len = 1 if _src == "user" else 2

    for cand in extract_candidates(content):
        try:
            from world.graph_feed import is_ast_noise_candidate

            if is_ast_noise_candidate(
                cand.get("kind") or "",
                cand.get("gauche") or "",
                cand.get("rel") or "",
                cand.get("droite") or "",
                min_len=_min_len,
            ):
                continue
        except Exception:
            pass

        ok_graph = True
        if write_graph:
            res = write_candidate_to_graph(
                user_id, cand, media_uri=media_uri, obs_id=obs_id
            )
            ok_graph = bool(res.get("ok"))
            if not ok_graph:
                # Ancrage quand même (évidence) même si graphe a refusé
                pass
        if upsert_link(
            conn,
            fact_id=fact_id,
            user_id=user_id,
            kind=cand.get("kind") or "pair",
            gauche=cand.get("gauche") or "",
            rel=cand.get("rel") or "",
            droite=cand.get("droite") or "",
            via=via if ok_graph else "candidate",
        ):
            links += 1
            written.append({**cand, "graph_ok": ok_graph})

    if links == 0:
        sym = fallback_symbol(content)
        if not sym:
            return {"ok": False, "error": "impossible d'ancrer le fait au graphe", "links": 0}
        # Ancrage symbole : instance douce dans un set technique (pas métier inventé)
        if write_graph:
            try:
                add_instance(user_id, sym, "fait_memoire")
            except Exception:
                pass
        if upsert_link(
            conn,
            fact_id=fact_id,
            user_id=user_id,
            kind="symbol",
            gauche=sym,
            via="fallback" if via == "extract" else via,
        ):
            links += 1
            written.append({"kind": "symbol", "gauche": sym, "graph_ok": True})

    return {
        "ok": links > 0,
        "links": links,
        "written": written,
        "source": source,
    }


def backfill_ungrounded(
    user_id: str,
    *,
    limit: int = 100,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Faits sans link → extract + graphe + links (via=backfill)."""
    conn = get_connection()
    try:
        ensure_table(conn)
        rows = conn.execute(
            """
            SELECT f.id::text AS id, f.content, f.source, f.tags
            FROM facts f
            WHERE f.user_id = %s
              AND NOT EXISTS (
                SELECT 1 FROM fact_graph_links l WHERE l.fact_id = f.id
              )
            ORDER BY f.created_at ASC
            LIMIT %s
            """,
            (user_id, max(1, min(int(limit), 500))),
        ).fetchall()
        items = [dict(r) for r in (rows or [])]
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "pending": len(items),
                "sample": [i.get("id") for i in items[:10]],
            }
        linked = 0
        errors: list[str] = []
        for it in items:
            try:
                out = commit_graph_for_fact(
                    conn,
                    user_id=user_id,
                    fact_id=str(it["id"]),
                    content=str(it.get("content") or ""),
                    source=str(it.get("source") or "user"),
                    tags=list(it.get("tags") or []),
                    via="backfill",
                    write_graph=True,
                )
                if out.get("ok"):
                    linked += 1
                else:
                    errors.append(f"{it['id']}: {out.get('error')}")
            except Exception as exc:
                errors.append(f"{it.get('id')}: {exc}")
        conn.commit()
        return {
            "ok": len(errors) == 0,
            "scanned": len(items),
            "linked": linked,
            "errors": errors[:20],
            "ungrounded_left": count_ungrounded(user_id),
            "by_via": links_by_via(user_id),
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
