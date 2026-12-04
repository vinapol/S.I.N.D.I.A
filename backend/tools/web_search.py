"""Recherche web — Serper / Brave (si clé) + DuckDuckGo (fallback)."""

from __future__ import annotations

import os
import re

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

# Mots d'orchestration / fluff à retirer lors d'un retry simplifié
_FLUFF_RE = re.compile(
    r"(?i)\b(?:"
    r"note(?:s)?\s+de\s+recherche|research[- ]?notes?|"
    r"brief\s+concurren\w*|rapport|report|veille|"
    r"documente(?:r)?|recherche(?:r)?|synth[eè]se|"
    r"avec\s+sources?|sur\s+le\s+web|"
    r"latest|derni[eè]res?|r[eé]cent(?:e|es|s)?|"
    r"please|peux[- ]tu|pourrais[- ]tu"
    r")\b"
)
_YEAR_CONSTRAINT_RE = re.compile(
    r"(?i)\b(?:"
    r"(?:after|before|since|until|depuis|avant|apr[eè]s)\s*:?\s*\d{4}"
    r"|(?:en|in|année|year)\s+\d{4}"
    r"|\b20[2-9]\d\b"
    r")\b"
)
_EMPTY_RESULT_MARKERS = (
    "no results found",
    "no result",
    "aucun résultat",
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


def _is_empty_result_error(err: BaseException | str | None) -> bool:
    text = str(err or "").strip().lower()
    if not text:
        return False
    return any(m in text for m in _EMPTY_RESULT_MARKERS)


def _simplify_query(query: str, *, aggressive: bool = False) -> str:
    """Retire contraintes année / fluff ; garde les tokens utiles."""
    q = (query or "").strip()
    if not q:
        return ""
    q = _YEAR_CONSTRAINT_RE.sub(" ", q)
    q = _FLUFF_RE.sub(" ", q)
    q = re.sub(r"[«»\"'`]", " ", q)
    q = re.sub(r"\s+", " ", q).strip(" ?.!,;:|-")
    if aggressive:
        # Garde l'ordre ; tokens denses (marques / acronymes / mots ≥ 3)
        tokens = [
            t
            for t in q.split()
            if len(t) >= 3 or re.search(r"[A-Z0-9]", t)
        ]
        q = " ".join(tokens[:8])
    else:
        words = q.split()
        if len(words) > 12:
            q = " ".join(words[:12])
    return q.strip()


def _query_variants(query: str) -> list[str]:
    """Query originale + simplifiées (sans année, puis agressive)."""
    seen: set[str] = set()
    out: list[str] = []
    for cand in (
        (query or "").strip(),
        _simplify_query(query, aggressive=False),
        _simplify_query(query, aggressive=True),
    ):
        c = (cand or "").strip()
        if not c:
            continue
        key = c.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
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
    # yahoo est le plus fiable côté ddgs en pratique ; bing/ddg lèvent souvent
    # « No results found » → on les garde en fallback + mojeek.
    raw = (
        os.getenv("WEB_SEARCH_DDGS_BACKENDS")
        or "yahoo,bing,duckduckgo,mojeek"
    ).strip()
    return [b.strip() for b in raw.split(",") if b.strip()]


def _search_ddgs(query: str, n: int) -> list[dict]:
    """ddgs « default » échoue souvent (No results) — on enchaîne des backends.

    « No results found » → liste vide (soft), pas d'exception.
    Autres erreurs : re-raise seulement si *tous* les backends ont planté
    sans empty soft.
    """
    last_hard: Exception | None = None
    saw_empty = False
    for backend in _ddgs_backends():
        try:
            rows = list(DDGS().text(query, max_results=n, backend=backend))
        except Exception as e:
            if _is_empty_result_error(e):
                saw_empty = True
                continue
            last_hard = e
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
        saw_empty = True

    if last_hard is not None and not saw_empty:
        raise last_hard
    return []


def _try_providers(
    q: str, n: int
) -> tuple[list[dict], str, dict[str, str]]:
    """Serper → Brave → DDGS. Retourne (data, provider, provider_errors)."""
    provider_errors: dict[str, str] = {}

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
            return rows, name, provider_errors
        if rows is not None and len(rows) == 0:
            provider_errors[name] = provider_errors.get(name) or "empty"

    try:
        data = _search_ddgs(q, n)
        if not data:
            provider_errors["ddgs"] = "empty"
        return data, "ddgs", provider_errors
    except Exception as e:
        provider_errors["ddgs"] = str(e)
        raise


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
    queries_tried: list[str] = []
    hard_err: str | None = None

    for variant in _query_variants(q):
        queries_tried.append(variant)
        try:
            rows, prov, errs = _try_providers(variant, n)
        except Exception as e:
            hard_err = str(e)
            provider_errors["ddgs"] = hard_err
            # Retry variantes sauf vraie panne fatale sans empty
            if _is_empty_result_error(e):
                continue
            # Erreur réseau : on tente encore les variantes (backends flaky)
            continue
        for k, v in errs.items():
            provider_errors[k] = v
        if rows:
            data = rows
            provider = prov
            q = variant
            hard_err = None
            break

    if not data:
        # Soft empty après retries — pas d'échec dur « No results found »
        out = {
            "ok": True,
            "user_id": user_id,
            "query": q,
            "query_raw": query_raw,
            "provider": provider,
            "count": 0,
            "data": [],
            "empty": True,
            "queries_tried": queries_tried,
        }
        if provider_errors:
            out["provider_errors"] = provider_errors
            if "brave" in provider_errors:
                out["brave_error"] = provider_errors["brave"]
        if hard_err and not _is_empty_result_error(hard_err):
            # Tous les backends ont vraiment planté (réseau)
            return {
                "ok": False,
                "error": f"search failed: {hard_err}",
                "query": q,
                "query_raw": query_raw,
                "provider_errors": provider_errors or None,
                "queries_tried": queries_tried,
                "empty": True,
                "can_retry": True,
            }
        return out

    out = {
        "ok": True,
        "user_id": user_id,
        "query": q,
        "query_raw": query_raw,
        "provider": provider,
        "count": len(data),
        "data": data,
        "apis": {
            "serper": bool(_serper_key()),
            "brave": bool(_brave_key()),
        },
    }
    if len(queries_tried) > 1:
        out["queries_tried"] = queries_tried
    if provider_errors and provider == "ddgs":
        out["provider_errors"] = provider_errors
        # compat anciens tests / debug
        if "brave" in provider_errors:
            out["brave_error"] = provider_errors["brave"]
    if provider == "ddgs" and not out["apis"]["serper"] and not out["apis"]["brave"]:
        out["hint"] = (
            "Recherche via DDGS (flaky). Pour du stable : "
            "renseigne SERPER_API_KEY ou BRAVE_API_KEY dans backend/.env."
        )
    return out
