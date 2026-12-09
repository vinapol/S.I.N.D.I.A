"""Remplit le graphe ⊆/∈ à partir d'un texte ou d'une recherche web."""

from __future__ import annotations

from core.plan_next import _readable_urls
from db import get_connection
from tools.fill_relations_extract import extract_relations_json
from tools.web_read import read_page
from tools.web_search import web_search


def fill_relations(
    user_id: str,
    content: str | None = None,
    query: str | None = None,
) -> dict:
    text = (content or "").strip()
    search_meta = None
    pages_meta: list[dict] = []
    if not text and query:
        hit = web_search(user_id=user_id, query=query, max_results=5)
        if not hit.get("ok"):
            return hit
        search_meta = {"query": query, "count": hit.get("count"), "data": hit.get("data")}
        parts = [
            f"{r.get('title','')}\n{r.get('snippet','')}\n{r.get('url','')}"
            for r in (hit.get("data") or [])
        ]
        # Lecture réelle des 2 premières pages lisibles : extraire depuis le
        # texte complet, pas seulement les snippets.
        for url in _readable_urls(hit, 2):
            pr = read_page(user_id=user_id, url=url)
            if not pr.get("ok"):
                continue
            row = (pr.get("data") or [{}])[0]
            pages_meta.append(
                {"url": pr.get("url"), "title": (pr.get("title") or "")[:120]}
            )
            parts.append((row.get("text") or "")[:3000])
        text = f"Requête: {query}\n\n" + "\n\n".join(parts)
    if not text:
        return {"ok": False, "error": "content ou query requis"}

    extracted = extract_relations_json(text, user_id=user_id)
    if not extracted.get("ok"):
        return extracted

    from core.system_relations import filter_extracted_relations

    extracted = filter_extracted_relations(extracted)

    if pages_meta and pages_meta[0].get("url"):
        source_tag = f"web:{pages_meta[0]['url']}"
    elif search_meta and search_meta.get("query"):
        source_tag = f"web:{search_meta['query']}"
    elif (content or "").strip():
        # Contenu fourni (doc joint / artefact) — pas une veille web
        source_tag = "doc:content"
    else:
        source_tag = "web:content"

    stored = persist_extracted(user_id, extracted, source=source_tag)
    return {
        "ok": True,
        "user_id": user_id,
        "source": source_tag,
        "search": search_meta,
        "pages": pages_meta,
        "extracted": {
            "subsets": extracted["subsets"],
            "instances": extracted["instances"],
            "pairs": extracted["pairs"],
            "decls": extracted["decls"],
        },
        "dropped_system_pairs": extracted.get("dropped_system_pairs") or [],
        "dropped_system_decls": extracted.get("dropped_system_decls") or [],
        "stored": stored,
        "data": stored.get("items", []),
    }


def persist_extracted(
    user_id: str, extracted: dict, source: str = "doc:content"
) -> dict:
    """Persiste un dict déjà extrait (pairs/subsets/…) en candidates pending."""
    from core.system_relations import filter_extracted_relations

    filtered = filter_extracted_relations(
        {
            "subsets": list(extracted.get("subsets") or []),
            "instances": list(extracted.get("instances") or []),
            "pairs": list(extracted.get("pairs") or []),
            "decls": list(extracted.get("decls") or []),
        }
    )
    return _persist(user_id, filtered, source=source)


def _persist(user_id: str, extracted: dict, source: str = "web") -> dict:
    """Insère les relations extraites en file de validation (relation_candidates).

    Phase 9 : rien n'entre directement dans le graphe sans accord humain.
    Statut 'pending', fact_id NULL ok, source web:...
    """
    conn = get_connection()
    items: list[dict] = []
    ok_n, err_n = 0, 0
    try:
        candidates_to_insert: list[dict] = []
        for row in extracted.get("subsets") or []:
            c = (row.get("child") or "").strip()
            p = (row.get("parent") or "").strip()
            if c and p:
                candidates_to_insert.append({"kind": "subset", "gauche": c, "rel": "", "droite": p})
        for row in extracted.get("instances") or []:
            e = (row.get("element") or "").strip()
            s = (row.get("set_name") or "").strip()
            if e and s:
                candidates_to_insert.append({"kind": "instance", "gauche": e, "rel": "", "droite": s})
        from core.system_relations import is_system_relation

        for row in extracted.get("pairs") or []:
            l = (row.get("left_el") or "").strip()
            r = (row.get("rel_name") or "").strip()
            rt = (row.get("right_el") or "").strip()
            if l and r and rt and not is_system_relation(r):
                candidates_to_insert.append({"kind": "pair", "gauche": l, "rel": r, "droite": rt})

        for cand in candidates_to_insert:
            try:
                res = conn.execute(
                    """
                    INSERT INTO relation_candidates
                        (user_id, kind, gauche, rel, droite, fact_id, source, statut)
                    VALUES (%s, %s, %s, %s, %s, NULL, %s, 'pending')
                    ON CONFLICT (user_id, kind, gauche, rel, droite, statut)
                    DO NOTHING
                    RETURNING id
                    """,
                    (user_id, cand["kind"], cand["gauche"], cand["rel"], cand["droite"], source),
                ).fetchone()
                cand_id = str(res["id"]) if res else None
                items.append({**cand, "id": cand_id, "ok": True, "source": source, "statut": "pending"})
                ok_n += 1
            except Exception as e:
                items.append({**cand, "ok": False, "error": str(e)})
                err_n += 1
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok_count": 0, "error_count": 1, "error": str(e), "items": []}
    finally:
        conn.close()
    return {"ok_count": ok_n, "error_count": err_n, "items": items}
