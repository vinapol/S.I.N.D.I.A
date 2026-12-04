"""Recherche web — Serper / Brave (si clé) + ddgs (yahoo, bing, …).

Robustesse : cache TTL, intervalle minimum par backend, budget temps,
nouvelles tentatives (backoff + jitter) et disjoncteur. Une réponse vide
authentique (HTTP 200, zéro hit) n'est pas traitée comme un rate-limit.
"""

from __future__ import annotations

import contextvars
import logging
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field

import httpx
from ddgs import DDGS

log = logging.getLogger("sindia.web_search")

MAX_RESULTS = int(os.getenv("WEB_SEARCH_MAX", "5"))
_BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
_SERPER_URL = "https://google.serper.dev/search"
_CACHE_MAX = 256

# Mots d'orchestration / fluff retirés seulement sur une variante de repli.
_FLUFF_RE = re.compile(
    r"(?i)\b(?:"
    r"note(?:s)?\s+de\s+recherche|research[- ]?notes?|"
    r"brief\s+concurren\w*|rapport|report|veille|"
    r"documente(?:r)?|recherche(?:r)?|synth[eè]se|"
    r"avec\s+sources?|sur\s+le\s+web|"
    r"latest|news|derni[eè]res?|derniers?|r[eé]cent(?:e|es|s)?|"
    r"actualit[ée]s?|"
    r"please|peux[- ]tu|pourrais[- ]tu"
    r")\b"
)
# Opérateurs de date seulement. Une année nue (« élections 2027 »,
# « loi en 2026 ») reste : c'est souvent l'entité cherchée, pas une contrainte.
_YEAR_CONSTRAINT_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:after|before|since|until)\s*:\s*(?:19|20)\d{2}\b"
    r"|\b(?:depuis|avant|apr[eè]s|since|before|after|until)\s+(?:19|20)\d{2}\b"
    r")"
)
_EMPTY_RESULT_MARKERS = (
    "no results found",
    "no result",
    "aucun résultat",
)
_SKIP_FR = {
    "pas_de_cle": "pas de clé",
    "circuit_ouvert": "circuit ouvert",
    "budget": "budget temps épuisé",
    "transitoire": "erreur transitoire",
    "intervalle": "intervalle minimum",
}

_lock = threading.Lock()
_cache: dict[str, "_CacheEntry"] = {}
_last_call: dict[str, float] = {}
_breakers: dict[str, "_Breaker"] = {}


@dataclass
class _CacheEntry:
    expires: float
    rows: list[dict]


@dataclass
class _Breaker:
    failures: int = 0
    open_until: float = 0.0


@dataclass
class _SearchCtx:
    region: str
    language: str
    budget_s: float
    started: float
    skipped: list[dict] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    noted: set[str] = field(default_factory=set)
    saw_transient: bool = False
    saw_empty: bool = False
    saw_hard: bool = False
    hard_err: str | None = None
    cached: bool = False
    answered_by: str | None = None

    def remaining(self) -> float:
        return self.budget_s - (time.monotonic() - self.started)

    def exhausted(self) -> bool:
        return self.remaining() <= 0.05


_CTX: contextvars.ContextVar[_SearchCtx | None] = contextvars.ContextVar(
    "sindia_web_search_ctx", default=None
)


def reset_runtime_state() -> None:
    """Oublie cache, horloges d'intervalle et disjoncteurs (tests)."""
    with _lock:
        _cache.clear()
        _last_call.clear()
        _breakers.clear()


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _http_timeout() -> float:
    return _env_float(
        "WEB_SEARCH_HTTP_TIMEOUT",
        _env_float("WEB_SEARCH_BRAVE_TIMEOUT", 8.0),
    )


def _budget_seconds() -> float:
    return max(0.5, _env_float("WEB_SEARCH_BUDGET_S", 12.0))


def _cache_ttl() -> float:
    return max(0.0, _env_float("WEB_SEARCH_CACHE_TTL", 120.0))


def _max_retries() -> int:
    return max(0, _env_int("WEB_SEARCH_RETRIES", 1))


def _breaker_limit() -> int:
    return max(1, _env_int("WEB_SEARCH_BREAKER_FAILS", 3))


def _breaker_cooldown() -> float:
    return max(1.0, _env_float("WEB_SEARCH_BREAKER_COOLDOWN_S", 60.0))


def _min_interval(backend: str) -> float:
    specific = os.getenv(f"WEB_SEARCH_MIN_INTERVAL_{backend.upper()}_S")
    if specific is not None and str(specific).strip() != "":
        try:
            return max(0.0, float(specific))
        except ValueError:
            return 0.0
    return max(0.0, _env_float("WEB_SEARCH_MIN_INTERVAL_S", 0.0))


def _sleep(seconds: float) -> None:
    if seconds and seconds > 0:
        time.sleep(seconds)


def _backoff(attempt: int) -> float:
    """Backoff exponentiel + jitter (attempt 0 = première nouvelle tentative)."""
    base = max(0.0, _env_float("WEB_SEARCH_RETRY_BASE_S", 0.25))
    cap = max(0.0, _env_float("WEB_SEARCH_RETRY_MAX_S", 2.0))
    if base <= 0 or cap <= 0:
        return 0.0
    delay = min(cap, base * (2 ** max(0, attempt)))
    # Jitter ajouté, plafonné pour rester sous le cap * 1.25.
    jitter = delay * random.uniform(0.0, 0.25)
    return min(cap * 1.25, delay + jitter)


def _brave_key() -> str:
    return (os.getenv("BRAVE_API_KEY") or "").strip()


def _serper_key() -> str:
    return (os.getenv("SERPER_API_KEY") or "").strip()


def _default_region() -> str:
    return (os.getenv("WEB_SEARCH_REGION") or "fr-fr").strip() or "fr-fr"


def _split_region(region: str) -> tuple[str, str]:
    """« fr-fr » / « us-en » → (pays, langue). Format ddgs : pays-langue."""
    raw = (region or "fr-fr").strip().lower().replace("_", "-")
    if "-" in raw:
        country, lang = raw.split("-", 1)
        if len(country) == 2 and len(lang) == 2:
            return country, lang
    if len(raw) == 2:
        return raw, raw
    return "fr", "fr"


def _norm_query(query: str) -> str:
    return re.sub(r"\s+", " ", (query or "").strip()).casefold()


def _cache_key(backend: str, query: str, region: str) -> str:
    return f"{backend}|{(region or '').casefold()}|{_norm_query(query)}"


def _cache_get(backend: str, query: str, region: str) -> list[dict] | None:
    ttl = _cache_ttl()
    if ttl <= 0:
        return None
    key = _cache_key(backend, query, region)
    now = time.monotonic()
    with _lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        if entry.expires <= now:
            _cache.pop(key, None)
            return None
        return [dict(r) for r in entry.rows]


def _cache_put(backend: str, query: str, region: str, rows: list[dict]) -> None:
    ttl = _cache_ttl()
    if ttl <= 0 or not rows:
        return
    key = _cache_key(backend, query, region)
    now = time.monotonic()
    with _lock:
        expired = [k for k, entry in _cache.items() if entry.expires <= now]
        for k in expired:
            _cache.pop(k, None)
        if key not in _cache and len(_cache) >= _CACHE_MAX:
            oldest = min(_cache.items(), key=lambda item: item[1].expires)
            _cache.pop(oldest[0], None)
        _cache[key] = _CacheEntry(
            expires=now + ttl,
            rows=[dict(r) for r in rows],
        )


def _breaker_open(name: str) -> bool:
    now = time.monotonic()
    with _lock:
        br = _breakers.get(name)
        if br is None:
            return False
        if br.open_until and br.open_until > now:
            return True
        if br.open_until and br.open_until <= now:
            br.open_until = 0.0
            br.failures = 0
        return False


def _breaker_fail(name: str) -> None:
    now = time.monotonic()
    with _lock:
        br = _breakers.setdefault(name, _Breaker())
        if br.open_until and br.open_until > now:
            return
        br.failures += 1
        if br.failures >= _breaker_limit():
            br.open_until = now + _breaker_cooldown()
            br.failures = 0
            log.info(
                "disjoncteur ouvert pour %s pendant %.0f s",
                name,
                _breaker_cooldown(),
            )


def _breaker_ok(name: str) -> None:
    with _lock:
        _breakers.pop(name, None)


def _note_skip(ctx: _SearchCtx, backend: str, reason: str) -> None:
    key = f"{backend}:{reason}"
    if key in ctx.noted:
        return
    ctx.noted.add(key)
    ctx.skipped.append({"backend": backend, "reason": reason})
    log.info(
        "backend %s ignoré : %s",
        backend,
        _SKIP_FR.get(reason, reason),
    )


def _is_empty_result_error(err: BaseException | str | None) -> bool:
    text = str(err or "").strip().lower()
    if not text:
        return False
    return any(m in text for m in _EMPTY_RESULT_MARKERS)


def _is_transient_message(err: str | None) -> bool:
    """429 / 5xx / « No results found » ddgs : rate-limit ou panne passagère.

    Distinct d'une vraie liste vide (appel réussi, zéro hit).
    """
    text = (err or "").strip().lower()
    if not text:
        return False
    if _is_empty_result_error(text):
        return True
    if "http_429" in text or "too many request" in text:
        return True
    if re.search(r"http_5\d\d", text):
        return True
    if re.search(r"\b(?:429|500|502|503|504)\b", text) and any(
        token in text
        for token in (
            "http",
            "status",
            "server",
            "gateway",
            "unavailable",
            "timeout",
        )
    ):
        return True
    return any(
        token in text
        for token in (
            "timeout",
            "timed out",
            "temporar",
            "connection",
            "connect error",
            "reset by peer",
            "unavailable",
            "bad gateway",
        )
    )


def _classify(rows: list[dict] | None, err: str | None) -> str:
    if err == "no_key":
        return "no_key"
    if err:
        return "transient" if _is_transient_message(err) else "hard"
    if rows:
        return "hit"
    if rows is not None:
        return "empty"
    return "hard"


def _public_error(err: str | None) -> str:
    text = (err or "").strip()
    text = re.sub(r"^transient:", "", text, flags=re.I).strip()
    return text[:300]


def _new_ctx(region: str, language: str = "fr") -> _SearchCtx:
    return _SearchCtx(
        region=region or _default_region(),
        language=language or "fr",
        budget_s=_budget_seconds(),
        started=time.monotonic(),
    )


def _ctx() -> _SearchCtx:
    ctx = _CTX.get()
    if ctx is None:
        ctx = _new_ctx(_default_region())
        _CTX.set(ctx)
    return ctx


def _call_timeout(ctx: _SearchCtx) -> float:
    return max(0.3, min(_http_timeout(), ctx.remaining()))


def _wait_interval(ctx: _SearchCtx, backend: str) -> bool:
    """False si l'attente ferait dépasser le budget (backend non appelé)."""
    interval = _min_interval(backend)
    if interval <= 0:
        return True
    with _lock:
        last = _last_call.get(backend, 0.0)
    wait = interval - (time.monotonic() - last)
    if wait <= 0:
        return True
    if wait > ctx.remaining():
        _note_skip(ctx, backend, "budget")
        return False
    log.info(
        "backend %s : pause %.2f s (intervalle minimum)",
        backend,
        wait,
    )
    _sleep(wait)
    if ctx.exhausted():
        _note_skip(ctx, backend, "budget")
        return False
    return True


def _mark_call(backend: str) -> None:
    with _lock:
        _last_call[backend] = time.monotonic()


def _run_backend(name: str, query: str, n: int, fn) -> tuple[list[dict] | None, str]:
    """Un backend : cache, disjoncteur, intervalle, essais, budget."""
    ctx = _ctx()
    cached = _cache_get(name, query, ctx.region)
    if cached is not None:
        ctx.cached = True
        ctx.answered_by = name
        log.info("cache recherche : %s pour %r (%s)", name, query, ctx.region)
        return cached, "hit"
    if _breaker_open(name):
        _note_skip(ctx, name, "circuit_ouvert")
        return None, "skipped"
    if ctx.exhausted():
        _note_skip(ctx, name, "budget")
        return None, "skipped"

    retries = _max_retries()
    last_kind = "hard"
    for attempt in range(retries + 1):
        if _breaker_open(name):
            _note_skip(ctx, name, "circuit_ouvert")
            return None, "skipped"
        if ctx.exhausted():
            _note_skip(ctx, name, "budget")
            return None, "skipped"
        if not _wait_interval(ctx, name):
            return None, "skipped"
        _mark_call(name)
        rows, err = fn(query, n)
        kind = _classify(rows, err)
        last_kind = kind
        if kind == "no_key":
            _note_skip(ctx, name, "pas_de_cle")
            return None, "skipped"
        if kind == "hit" and rows:
            _breaker_ok(name)
            _cache_put(name, query, ctx.region, rows)
            ctx.answered_by = name
            return rows, "hit"
        if kind == "empty":
            # Vraie liste vide : pas de nouvel essai, pas de disjoncteur.
            ctx.errors[name] = "empty"
            ctx.saw_empty = True
            return [], "empty"
        public = _public_error(err)
        if public:
            ctx.errors[name] = public
        if kind == "transient":
            ctx.saw_transient = True
            _breaker_fail(name)
            if attempt < retries and not _breaker_open(name) and not ctx.exhausted():
                delay = _backoff(attempt)
                if delay > ctx.remaining():
                    _note_skip(ctx, name, "budget")
                    return None, "skipped"
                if delay > 0:
                    log.info(
                        "backend %s erreur transitoire (%s), nouvel essai dans %.2f s",
                        name,
                        public or "transitoire",
                        delay,
                    )
                    _sleep(delay)
                continue
            return None, "transient"
        ctx.saw_hard = True
        ctx.hard_err = public or ctx.hard_err
        _breaker_fail(name)
        return None, "hard"
    return None, last_kind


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


def _simplify_query(query: str, *, aggressive: bool = False) -> str:
    """Retire opérateurs de date / fluff ; garde années et entités."""
    q = (query or "").strip()
    if not q:
        return ""
    q = _YEAR_CONSTRAINT_RE.sub(" ", q)
    q = _FLUFF_RE.sub(" ", q)
    q = re.sub(r"[«»\"'`]", " ", q)
    q = re.sub(r"\s+", " ", q).strip(" ?.!,;:|-")
    if aggressive:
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
    """Query originale + simplifiées (sans opérateur de date, puis agressive)."""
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
    ctx = _ctx()
    country, lang = _split_region(ctx.region)
    try:
        with httpx.Client(timeout=_call_timeout(ctx)) as client:
            resp = client.post(
                _SERPER_URL,
                headers={
                    "X-API-KEY": key,
                    "Content-Type": "application/json",
                },
                json={"q": query, "num": n, "gl": country, "hl": lang},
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
    ctx = _ctx()
    country, lang = _split_region(ctx.region)
    try:
        with httpx.Client(timeout=_call_timeout(ctx)) as client:
            resp = client.get(
                _BRAVE_URL,
                params={
                    "q": query,
                    "count": n,
                    "country": country.upper(),
                    "search_lang": lang,
                },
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


def _search_one_ddgs(
    query: str, n: int, backend: str
) -> tuple[list[dict] | None, str | None]:
    # ddgs défaut « us-en » : la région du contexte (fr-fr par défaut) est imposée.
    region = _ctx().region or _default_region()
    try:
        raw = DDGS().text(
            query,
            max_results=n,
            backend=backend,
            region=region,
        )
        rows = list(raw or [])
    except Exception as e:
        return None, str(e)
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
    clean = [r for r in data if "bing.com/aclick" not in (r.get("url") or "")]
    if clean:
        return clean, None
    if data:
        return data, None
    return [], None


def _search_ddgs(query: str, n: int) -> list[dict]:
    """Enchaîne les backends ddgs. « No results found » est transitoire, pas un vide."""
    token = None
    if _CTX.get() is None:
        token = _CTX.set(_new_ctx(_default_region()))
    try:
        return _search_ddgs_body(query, n)
    finally:
        if token is not None:
            _CTX.reset(token)


def _search_ddgs_body(query: str, n: int) -> list[dict]:
    ctx = _ctx()
    last_hard: str | None = None
    saw_transient = False
    saw_empty = False
    for backend in _ddgs_backends():
        if ctx.exhausted():
            _note_skip(ctx, backend, "budget")
            break

        def _call(q: str, limit: int, backend: str = backend):
            return _search_one_ddgs(q, limit, backend)

        rows, kind = _run_backend(backend, query, n, _call)
        if kind == "hit" and rows:
            return rows
        if kind == "empty":
            saw_empty = True
            continue
        if kind == "transient":
            saw_transient = True
            continue
        if kind == "hard":
            last_hard = ctx.errors.get(backend) or last_hard
            continue
        # skipped (budget, circuit, intervalle) — déjà noté sur le contexte
    if last_hard and not saw_transient and not saw_empty:
        raise RuntimeError(last_hard)
    if saw_transient:
        ctx.saw_transient = True
    if saw_empty:
        ctx.saw_empty = True
    return []


def _try_providers(q: str, n: int) -> tuple[list[dict], str, dict[str, str]]:
    """Serper → Brave → DDGS. Retourne (data, provider, provider_errors)."""
    ctx = _ctx()
    errors = ctx.errors

    for name, fn, has_key in (
        ("serper", _search_serper, bool(_serper_key())),
        ("brave", _search_brave, bool(_brave_key())),
    ):
        if ctx.exhausted():
            _note_skip(ctx, name, "budget")
            break
        if not has_key:
            _note_skip(ctx, name, "pas_de_cle")
            continue
        rows, kind = _run_backend(name, q, n, fn)
        if kind == "hit" and rows:
            return rows, name, errors
        if ctx.exhausted():
            _note_skip(ctx, name, "budget")
            break

    if ctx.exhausted():
        return [], "ddgs", errors
    try:
        data = _search_ddgs(q, n)
    except Exception as e:
        errors["ddgs"] = str(e)
        ctx.saw_hard = True
        ctx.hard_err = str(e)
        raise
    if not data and "ddgs" not in errors and ctx.saw_empty and not ctx.saw_transient:
        errors["ddgs"] = "empty"
    return data, "ddgs", errors


def _empty_reason(ctx: _SearchCtx) -> str:
    if any(item.get("reason") == "budget" for item in ctx.skipped):
        return "budget"
    # Disjoncteur ou 429 / « No results found » : ce n'est pas un vrai zéro hit.
    if ctx.saw_transient or any(
        item.get("reason") == "circuit_ouvert" for item in ctx.skipped
    ):
        return "transient"
    return "no_hits"


def _finish_log(ctx: _SearchCtx, provider: str, query: str) -> None:
    who = ctx.answered_by or provider or "aucun"
    skipped = ", ".join(
        f"{item.get('backend')} ({_SKIP_FR.get(item.get('reason') or '', item.get('reason'))})"
        for item in ctx.skipped
    ) or "aucun"
    log.info(
        "recherche web : réponse de %s, région %s, langue %s, query %r ; ignorés : %s",
        who,
        ctx.region,
        ctx.language,
        query,
        skipped,
    )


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

    from input.search_query import resolve_search_region

    region, language = resolve_search_region(q)
    n = max(1, min(max_results or MAX_RESULTS, 10))
    ctx = _new_ctx(region, language)
    token = _CTX.set(ctx)
    provider = "ddgs"
    data: list[dict] = []
    queries_tried: list[str] = []
    try:
        for variant in _query_variants(q):
            if ctx.exhausted():
                _note_skip(ctx, "*", "budget")
                break
            queries_tried.append(variant)
            try:
                rows, prov, _errs = _try_providers(variant, n)
            except Exception as e:
                ctx.saw_hard = True
                ctx.hard_err = str(e)
                ctx.errors["ddgs"] = ctx.hard_err
                if ctx.exhausted():
                    _note_skip(ctx, "*", "budget")
                    break
                continue
            if rows:
                data = rows
                provider = prov
                q = variant
                ctx.hard_err = None
                break
    finally:
        _CTX.reset(token)

    _finish_log(ctx, provider if data else "", q)
    base = {
        "user_id": user_id,
        "query": q,
        "query_raw": query_raw,
        "region": ctx.region,
        "language": ctx.language,
    }
    if ctx.answered_by:
        base["backend"] = ctx.answered_by
    if ctx.cached:
        base["cached"] = True
    if ctx.skipped:
        base["skipped"] = list(ctx.skipped)

    if not data:
        reason = _empty_reason(ctx)
        # Panne franche (réseau / 4xx hors 429) sans vide ni rate-limit.
        if (
            ctx.saw_hard
            and not ctx.saw_transient
            and not ctx.saw_empty
            and reason != "budget"
        ):
            return {
                "ok": False,
                "error": f"search failed: {ctx.hard_err or 'backend'}",
                "provider_errors": dict(ctx.errors) or None,
                "queries_tried": queries_tried,
                "empty": True,
                "empty_reason": "hard",
                "can_retry": True,
                **base,
            }
        out = {
            "ok": True,
            "provider": provider,
            "count": 0,
            "data": [],
            "empty": True,
            "empty_reason": reason,
            "queries_tried": queries_tried,
            **base,
        }
        if reason in {"transient", "budget"}:
            out["can_retry"] = True
        if ctx.errors:
            out["provider_errors"] = dict(ctx.errors)
            if "brave" in ctx.errors:
                out["brave_error"] = ctx.errors["brave"]
        return out

    out = {
        "ok": True,
        "provider": provider,
        "count": len(data),
        "data": data,
        **base,
        "apis": {
            "serper": bool(_serper_key()),
            "brave": bool(_brave_key()),
        },
    }
    if len(queries_tried) > 1:
        out["queries_tried"] = queries_tried
    if ctx.errors and provider == "ddgs":
        out["provider_errors"] = dict(ctx.errors)
        if "brave" in ctx.errors:
            out["brave_error"] = ctx.errors["brave"]
    if provider == "ddgs" and not out["apis"]["serper"] and not out["apis"]["brave"]:
        out["hint"] = (
            "Recherche via DDGS (flaky). Pour du stable : "
            "renseigne SERPER_API_KEY ou BRAVE_API_KEY dans backend/.env."
        )
    return out
