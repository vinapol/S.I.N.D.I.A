"""Recherche web — Serper / Brave (si clé) + DuckDuckGo (fallback)."""

from __future__ import annotations

import os

import httpx
from ddgs import DDGS

MAX_RESULTS = int(os.getenv("WEB_SEARCH_MAX", "5"))
_BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
_SERPER_URL = "https://google.serper.dev/search"
_HTTP_TIMEOUT = float(
    os.getenv("WEB_SEARCH_HTTP_TIMEOUT")
    or os.getenv("WEB_SEARCH_BRAVE_TIMEOUT")
    or "8"
)


def _brave_key() -> str:
    return (os.getenv("BRAVE_API_KEY") or "").strip()


def _serper_key() -> str:
    return (os.getenv("SERPER_API_KEY") or "").strip()


def _normalize_rows(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        title = (r.get("title") or "").strip()
        url = (r.get("url") or r.get("href") or r.get("link") or "").strip()
        snippet = (
            r.get("snippet") or r.get("description") or r.get("body") or ""
        ).strip()
        if not url and not title:
            continue
        out.append({"title": title, "url": url, "snippet": snippet})
    return out


def _search_serper(query: str, n: int) -> tuple[list[dict] | None, str | None]:
    key = _serper_key()
    if not key:
        return None, "no_key"
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
            resp = client.post(
                _SERPER_URL,
                headers={
                    "X-API-KEY": key,
                    "Content-Type": "application/json",
                },
                json={"q": query, "num": n},
            )
            if resp.status_code >= 400:
                return None, f"http_{resp.status_code}"
            data = resp.json()
    except Exception as e:
        return None, f"serper_failed:{e}"

    organic = data.get("organic") if isinstance(data, dict) else None
    if not isinstance(organic, list):
        return [], None
    rows = [
        {
            "title": r.get("title") or "",
            "url": r.get("link") or "",
            "snippet": r.get("snippet") or "",
        }
        for r in organic[:n]
        if isinstance(r, dict)
    ]
    return _normalize_rows(rows), None


def _search_brave(query: str, n: int) -> tuple[list[dict] | None, str | None]:
    key = _brave_key()
    if not key:
        return None, "no_key"
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
            resp = client.get(
                _BRAVE_URL,
                params={"q": query, "count": n},
                headers={
                    "Accept": "application/json",
                    "X-Subscription-Token": key,
                },
            )
            if resp.status_code >= 400:
                return None, f"http_{resp.status_code}"
            data = resp.json()
    except Exception as e:
        return None, f"brave_failed:{e}"

    web = data.get("web") if isinstance(data, dict) else None
    results = (web or {}).get("results") if isinstance(web, dict) else None
    if not isinstance(results, list):
        return [], None
    rows = [
        {
            "title": r.get("title") or "",
            "url": r.get("url") or "",
            "snippet": r.get("description") or "",
        }
        for r in results[:n]
        if isinstance(r, dict)
    ]
    return _normalize_rows(rows), None


def _ddgs_backends() -> list[str]:
    raw = (os.getenv("WEB_SEARCH_DDGS_BACKENDS") or "yahoo,bing,duckduckgo").strip()
    return [b.strip() for b in raw.split(",") if b.strip()]


def _search_ddgs(query: str, n: int) -> list[dict]:
    """ddgs « default » échoue souvent (No results) — on enchaîne des backends."""
    last_err: Exception | None = None
    for backend in _ddgs_backends():
        try:
            rows = list(DDGS().text(query, max_results=n, backend=backend))
        except Exception as e:
            last_err = e
            continue
        data = _normalize_rows(
            [
                {
                    "title": r.get("title") or "",
                    "url": r.get("href") or r.get("link") or "",
                    "snippet": r.get("body") or r.get("snippet") or "",
                }
                for r in rows
                if isinstance(r, dict)
            ]
        )
        # Filtre pubs bing aclick si d'autres hits existent
        clean = [
            r
            for r in data
            if "bing.com/aclick" not in (r.get("url") or "")
        ]
        if clean:
            return clean
        if data:
            return data
    if last_err is not None:
        raise last_err
    return []


def web_search(
    user_id: str,
    query: str,
    max_results: int | None = None,
    content: str | None = None,
    skip_rewrite: bool = False,
) -> dict:
    raw_message = (content or "").strip()
    query_in = (query or "").strip()
    query_raw = raw_message or query_in
    if not query_raw:
        return {"ok": False, "error": "query requis"}

    if skip_rewrite:
        q = query_in or raw_message
    else:
        from input.search_query import rewrite_search_query

        q = rewrite_search_query(raw_message or query_raw, query_in or None)
    q = (q or query_raw).strip()
    if not q:
        return {"ok": False, "error": "query requis", "query_raw": query_raw}

    n = max(1, min(max_results or MAX_RESULTS, 10))
    provider = "ddgs"
    data: list[dict] = []
    provider_errors: dict[str, str] = {}

    # Ordre : Serper (Google) → Brave → DuckDuckGo
    for name, fn, has_key in (
        ("serper", _search_serper, bool(_serper_key())),
        ("brave", _search_brave, bool(_brave_key())),
    ):
        if not has_key:
            continue
        rows, err = fn(q, n)
        if err:
            provider_errors[name] = err
        if rows:
            data = rows
            provider = name
            break
        if rows is not None and len(rows) == 0:
            provider_errors[name] = provider_errors.get(name) or "empty"

    if not data:
        try:
            data = _search_ddgs(q, n)
            provider = "ddgs"
        except Exception as e:
            return {
                "ok": False,
                "error": f"search failed: {e}",
                "query": q,
                "query_raw": query_raw,
                "provider_errors": provider_errors or None,
            }

    out = {
        "ok": True,
        "user_id": user_id,
        "query": q,
        "query_raw": query_raw,
        "provider": provider,
        "count": len(data),
        "data": data,
    }
    if provider_errors and provider == "ddgs":
        out["provider_errors"] = provider_errors
        # compat anciens tests / debug
        if "brave" in provider_errors:
            out["brave_error"] = provider_errors["brave"]
    return out
