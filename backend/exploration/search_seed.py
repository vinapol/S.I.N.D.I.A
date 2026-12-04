"""Veille autonome : web_search déterministe + gate LLM → enqueue errance."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from exploration import relevance as relevance_mod
from exploration.web_wander import MAX_QUEUE, enqueue_links, normalize_url, web_stats
from core.identity import DEFAULT_USER_ID

SEED_INTERVAL_S = int(os.getenv("WEB_SEARCH_SEED_INTERVAL_S", "120") or "120")
MAX_PER_TICK = int(os.getenv("WEB_SEARCH_SEED_MAX_PER_TICK", "5") or "5")
MAX_QUERIES = int(os.getenv("WEB_SEARCH_SEED_MAX_QUERIES", "3") or "3")
PENDING_CAP = int(os.getenv("WEB_SEARCH_SEED_PENDING_CAP", "12") or "12")


def _env_on(name: str, default: str = "1") -> bool:
    return (os.getenv(name, default) or default).strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
        "",
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _seed_bucket(state: dict) -> dict[str, Any]:
    seed = state.get("search_seed")
    if not isinstance(seed, dict):
        seed = {
            "queries": 0,
            "hits": 0,
            "retained": 0,
            "dropped": 0,
            "last_run": None,
            "last_error": None,
            "last_queries": [],
            "history": [],
        }
        state["search_seed"] = seed
    seed.setdefault("queries", 0)
    seed.setdefault("hits", 0)
    seed.setdefault("retained", 0)
    seed.setdefault("dropped", 0)
    seed.setdefault("last_queries", [])
    seed.setdefault("history", [])
    return seed


def collect_topics(state: dict, user_id: str = DEFAULT_USER_ID) -> list[str]:
    """Sujets exploration + thèmes + mots-clés veille + projet actif."""
    out: list[str] = []

    def _add(items: Any) -> None:
        for s in items or []:
            t = " ".join(str(s).strip().split())
            if t and t.casefold() not in {x.casefold() for x in out}:
                out.append(t)

    _add(state.get("sujets"))
    try:
        from session.themes import load_themes, load_veille

        _add((load_themes() or {}).get("sujets"))
        veille = load_veille() or {}
        _add(veille.get("sujets"))
        _add(veille.get("mots_cles"))
    except Exception:
        pass
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id) or {}
        _add([proj.get("name"), proj.get("description")])
    except Exception:
        pass
    return out[:30]


# Alias plan / anciens appels
collect_sujets = collect_topics


def _search_year() -> int:
    """Année courante (horloge SINDIA_NOW), pas une année figée dans le code."""
    try:
        from core.horloge import maintenant

        return int(maintenant().year)
    except Exception:
        return datetime.now().year


def build_queries(
    sujets: list[str],
    *,
    max_queries: int | None = None,
    limit: int | None = None,
) -> list[str]:
    """1–3 queries courtes déterministes (pas de rewrite LLM)."""
    n = max_queries if max_queries is not None else (
        limit if limit is not None else MAX_QUERIES
    )
    n = max(1, min(int(n), 5))
    clean = [s for s in sujets if s and len(s) >= 2][:12]
    if not clean:
        clean = ["freelance prospection développement", "veille marché SI"]
    year = _search_year()
    templates = (
        "{s} freelance France",
        "{s} prospection missions",
        "actualité {s} " + str(year),
    )
    queries: list[str] = []
    for i, s in enumerate(clean):
        tpl = templates[i % len(templates)]
        q = tpl.format(s=s).strip()
        if q and q.casefold() not in {x.casefold() for x in queries}:
            queries.append(q[:120])
        if len(queries) >= n:
            break
    return queries[:n]


def _known_urls(state: dict) -> set[str]:
    out: set[str] = set()
    for e in state.get("web_links") or []:
        if not isinstance(e, dict):
            continue
        n = normalize_url(str(e.get("url") or ""))
        if n:
            out.add(n)
    seed = state.get("search_seed") if isinstance(state.get("search_seed"), dict) else {}
    for h in seed.get("history") or []:
        if not isinstance(h, dict):
            continue
        for u in h.get("retained_urls") or []:
            n = normalize_url(str(u))
            if n:
                out.add(n)
    return out


def _cooldown_active(state: dict) -> bool:
    seed = _seed_bucket(state)
    last = (seed.get("last_run") or "")[:40]
    if not last:
        return False
    try:
        ts = datetime.fromisoformat(last.replace("Z", "+00:00"))
        age = (
            datetime.now(timezone.utc) - ts.astimezone(timezone.utc)
        ).total_seconds()
        return age < max(30, SEED_INTERVAL_S)
    except Exception:
        return False


def should_run(state: dict | None = None) -> bool:
    """True si un tick de seed est autorisé (auto + file + cooldown)."""
    from exploration import engine

    if not _env_on("WEB_SEARCH_SEED_AUTO", "1"):
        return False
    st = state if state is not None else engine._load_state()
    if not st.get("active"):
        return False
    web = web_stats(st)
    if int(web.get("pending") or 0) >= PENDING_CAP:
        return False
    if len(st.get("web_links") or []) >= MAX_QUEUE:
        return False
    if _cooldown_active(st):
        return False
    return True


def step(
    state: dict | None = None,
    *,
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
) -> dict[str, Any]:
    """Un tour de seed search. Mute `state` (persisté par l'appelant / engine)."""
    from exploration import engine

    owned = state is None
    st = state if state is not None else engine._load_state()
    seed = _seed_bucket(st)

    if not force and not _env_on("WEB_SEARCH_SEED_AUTO", "1"):
        return {"ok": True, "skipped": True, "reason": "disabled", "search_seed": dict(seed)}

    web = web_stats(st)
    pending = int(web.get("pending") or 0)
    if pending >= PENDING_CAP or len(st.get("web_links") or []) >= MAX_QUEUE:
        return {
            "ok": True,
            "skipped": True,
            "reason": "queue_full",
            "search_seed": dict(seed),
        }

    if not force and _cooldown_active(st):
        return {
            "ok": True,
            "skipped": True,
            "reason": "cooldown",
            "search_seed": dict(seed),
        }

    topics = collect_topics(st, user_id=user_id)
    queries = build_queries(topics)
    known = _known_urls(st)
    retained_urls: list[str] = []
    dropped = 0
    hits_total = 0

    from tools.web_search import web_search

    for q in queries:
        try:
            res = web_search(
                user_id,
                q,
                max_results=min(5, MAX_PER_TICK),
                skip_rewrite=True,
            )
        except Exception as e:
            seed["last_error"] = f"search:{e}"[:200]
            continue
        seed["queries"] = int(seed.get("queries") or 0) + 1
        if not res.get("ok"):
            seed["last_error"] = str(res.get("error") or "search_failed")[:200]
            continue
        rows = [r for r in (res.get("data") or []) if isinstance(r, dict)]
        hits_total += len(rows)
        for r in rows:
            if len(retained_urls) >= MAX_PER_TICK:
                break
            url = normalize_url(str(r.get("url") or ""))
            if not url or url in known:
                dropped += 1
                continue
            verdict = relevance_mod.score_hit(
                sujets=topics,
                title=str(r.get("title") or ""),
                url=url,
                snippet=str(r.get("snippet") or ""),
            )
            if verdict.get("ok") and verdict.get("relevant"):
                retained_urls.append(url)
                known.add(url)
            else:
                dropped += 1
        if len(retained_urls) >= MAX_PER_TICK:
            break

    added = 0
    if retained_urls:
        added = enqueue_links(st, retained_urls, seed=True)

    seed["hits"] = int(seed.get("hits") or 0) + hits_total
    seed["retained"] = int(seed.get("retained") or 0) + len(retained_urls)
    seed["dropped"] = int(seed.get("dropped") or 0) + dropped
    seed["last_run"] = _now_iso()
    seed["last_queries"] = list(queries)
    if retained_urls:
        seed["last_error"] = None
    hist = list(seed.get("history") or [])
    hist.append(
        {
            "at": seed["last_run"],
            "queries": queries,
            "hits": hits_total,
            "retained_urls": retained_urls[:MAX_PER_TICK],
            "dropped": dropped,
            "added": added,
        }
    )
    seed["history"] = hist[-20:]
    st["search_seed"] = seed

    if owned:
        engine._save_state(st)

    return {
        "ok": True,
        "skipped": False,
        "sujets": topics[:10],
        "queries": queries,
        "hits": hits_total,
        "retained": len(retained_urls),
        "dropped": dropped,
        "added": added,
        "retained_urls": retained_urls,
        "search_seed": dict(seed),
    }


def maybe_step(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Entrée scheduler : charge/sauve l'état engine."""
    from exploration import engine

    if not engine.is_active():
        return {"ok": True, "skipped": True, "reason": "inactive"}
    st = engine._load_state()
    out = step(st, user_id=user_id, force=False)
    if not out.get("skipped"):
        engine._save_state(st)
    return out


def bootstrap_auto() -> dict[str, Any]:
    """Au démarrage API : active exploration + seeds veille si configuré."""
    from exploration import engine

    out: dict[str, Any] = {"ok": True, "started": False, "veille": None}
    if not _env_on("WEB_SEARCH_SEED_AUTO", "1"):
        out["skipped"] = True
        return out
    try:
        if not engine.is_active():
            engine.start()
            out["started"] = True
    except Exception as e:
        out["ok"] = False
        out["error"] = f"start:{e}"
        return out
    try:
        from session.themes import VEILLE_ACTIVE, apply_veille_to_exploration

        if VEILLE_ACTIVE:
            out["veille"] = apply_veille_to_exploration(DEFAULT_USER_ID)
    except Exception as e:
        out["veille_error"] = str(e)[:200]
    return out
