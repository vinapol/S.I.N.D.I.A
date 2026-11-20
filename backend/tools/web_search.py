"""Recherche web (DuckDuckGo) — tool travail SINDIA."""

from __future__ import annotations

import os

from ddgs import DDGS

MAX_RESULTS = int(os.getenv("WEB_SEARCH_MAX", "5"))


def web_search(user_id: str, query: str, max_results: int | None = None) -> dict:
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "query requis"}
    n = max(1, min(max_results or MAX_RESULTS, 10))
    try:
        rows = list(DDGS().text(q, max_results=n))
    except Exception as e:
        return {"ok": False, "error": f"search failed: {e}", "query": q}

    data = [
        {
            "title": r.get("title") or "",
            "url": r.get("href") or r.get("link") or "",
            "snippet": r.get("body") or r.get("snippet") or "",
        }
        for r in rows
    ]
    return {
        "ok": True,
        "user_id": user_id,
        "query": q,
        "count": len(data),
        "data": data,
    }
