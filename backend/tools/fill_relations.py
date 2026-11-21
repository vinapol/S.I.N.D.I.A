"""Remplit le graphe ⊆/∈ à partir d'un texte ou d'une recherche web."""

from __future__ import annotations

from core.plan_next import _readable_urls
from core.relations_ops import add_pair, add_relation_decl
from core.relations_store import add_instance, add_subset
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

    extracted = extract_relations_json(text)
    if not extracted.get("ok"):
        return extracted

    stored = _persist(user_id, extracted)
    return {
        "ok": True,
        "user_id": user_id,
        "source": "search" if search_meta else "content",
        "search": search_meta,
        "pages": pages_meta,
        "extracted": {
            "subsets": extracted["subsets"],
            "instances": extracted["instances"],
            "pairs": extracted["pairs"],
            "decls": extracted["decls"],
        },
        "stored": stored,
        "data": stored.get("items", []),
    }


def _persist(user_id: str, extracted: dict) -> dict:
    items: list[dict] = []
    ok_n, err_n = 0, 0
    for row in extracted.get("subsets") or []:
        r = add_subset(user_id, row.get("child", ""), row.get("parent", ""))
        items.append(r)
        ok_n += int(r.get("ok", False))
        err_n += int(not r.get("ok", False))
    for row in extracted.get("instances") or []:
        r = add_instance(user_id, row.get("element", ""), row.get("set_name", ""))
        items.append(r)
        ok_n += int(r.get("ok", False))
        err_n += int(not r.get("ok", False))
    for row in extracted.get("decls") or []:
        r = add_relation_decl(
            user_id, row.get("name", ""), row.get("domain", ""), row.get("codomain", "")
        )
        items.append(r)
        ok_n += int(r.get("ok", False))
        err_n += int(not r.get("ok", False))
    for row in extracted.get("pairs") or []:
        r = add_pair(
            user_id,
            row.get("rel_name", ""),
            row.get("left_el", ""),
            row.get("right_el", ""),
        )
        items.append(r)
        ok_n += int(r.get("ok", False))
        err_n += int(not r.get("ok", False))
    return {"ok_count": ok_n, "error_count": err_n, "items": items}
