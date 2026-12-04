"""Veille autonome : web_search déterministe + gate LLM → enqueue errance."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from exploration import relevance as relevance_mod
from exploration.web_wander import MAX_QUEUE, enqueue_links, normalize_url, web_stats
from core.identity import DEFAULT_USER_ID

SEED_INTERVAL_S = int(os.getenv("WEB_SEARCH_SEED_INTERVAL_S", "600") or "600")
MAX_PER_TICK = int(os.getenv("WEB_SEARCH_SEED_MAX_PER_TICK", "3") or "3")
MAX_QUERIES = int(os.getenv("WEB_SEARCH_SEED_MAX_QUERIES", "1") or "1")
PENDING_CAP = int(os.getenv("WEB_SEARCH_SEED_PENDING_CAP", "12") or "12")
# Plafond Serper/DDGS par jour calendaire (crédits API)
DAILY_QUERIES_MAX = int(os.getenv("WEB_SEARCH_SEED_DAILY_QUERIES", "36") or "36")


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
            "day": None,
        }
        state["search_seed"] = seed
    seed.setdefault("queries", 0)
    seed.setdefault("hits", 0)
    seed.setdefault("retained", 0)
    seed.setdefault("dropped", 0)
    seed.setdefault("last_queries", [])
    seed.setdefault("history", [])
    return seed


def _seed_day(seed: dict[str, Any]) -> dict[str, Any]:
    """Compteur requêtes du jour (UTC date)."""
    today = datetime.now(timezone.utc).date().isoformat()
    day = seed.get("day")
    if not isinstance(day, dict) or day.get("date") != today:
        day = {"date": today, "queries": 0}
        seed["day"] = day
    day.setdefault("queries", 0)
    return day


def collect_topics(state: dict, user_id: str = DEFAULT_USER_ID) -> list[str]:
    """DayGoal actif d'abord, puis sujets exploration + thèmes + veille + projet."""
    out: list[str] = []

    def _add(items: Any) -> None:
        for s in items or []:
            t = " ".join(str(s).strip().split())
            if t and t.casefold() not in {x.casefold() for x in out}:
                out.append(t)

    try:
        from world.day_goal import active_topics

        _add(active_topics(user_id))
    except Exception:
        pass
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

    day = _seed_day(seed)
    if (
        not force
        and DAILY_QUERIES_MAX > 0
        and int(day.get("queries") or 0) >= DAILY_QUERIES_MAX
    ):
        return {
            "ok": True,
            "skipped": True,
            "reason": "daily_cap",
            "day": dict(day),
            "search_seed": dict(seed),
        }

    web = web_stats(st)
    pending = int(web.get("pending") or 0)
    queue_len = len(st.get("web_links") or [])
    if pending >= PENDING_CAP or queue_len >= MAX_QUEUE:
        # DayGoal actif : libérer la file plutôt que rester bloqué toute la journée
        day_goal_active = False
        try:
            from world.day_goal import get_day_goal

            day_goal_active = bool(get_day_goal(user_id).get("active"))
        except Exception:
            day_goal_active = False
        if day_goal_active:
            links = list(st.get("web_links") or [])
            kept = [e for e in links if e.get("statut") != "pending"]
            # garder un peu de pending récent seed
            pending_keep = [
                e for e in links if e.get("statut") == "pending" and e.get("seed")
            ][-max(1, PENDING_CAP // 3) :]
            st["web_links"] = (kept + pending_keep)[-MAX_QUEUE:]
            web = web_stats(st)
            pending = int(web.get("pending") or 0)
            if pending >= PENDING_CAP or len(st.get("web_links") or []) >= MAX_QUEUE:
                return {
                    "ok": True,
                    "skipped": True,
                    "reason": "queue_full",
                    "search_seed": dict(seed),
                }
        else:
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
    retained_hits: list[dict] = []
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
        day["queries"] = int(day.get("queries") or 0) + 1
        seed["day"] = day
        if not res.get("ok"):
            seed["last_error"] = str(res.get("error") or "search_failed")[:200]
            continue
        rows = [r for r in (res.get("data") or []) if isinstance(r, dict)]
        hits_total += len(rows)
        if DAILY_QUERIES_MAX > 0 and int(day.get("queries") or 0) >= DAILY_QUERIES_MAX:
            break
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
                retained_hits.append(
                    {
                        "url": url,
                        "title": str(r.get("title") or ""),
                        "snippet": str(r.get("snippet") or ""),
                        "score": float(verdict.get("score") or 0.5),
                        "query": q,
                    }
                )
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

    try:
        from world.day_goal import ingest_seed_hits

        ingest_seed_hits(
            user_id,
            queries=queries,
            hits=retained_hits,
            retained_urls=retained_urls,
        )
    except Exception:
        pass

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
        # Mandat actif → relancer l'exploration plutôt que skipper toute la journée
        try:
            from world.day_goal import bind_exploration, get_day_goal

            cur = get_day_goal(user_id)
            if cur.get("active"):
                bind_exploration(user_id, cur.get("goal"))
            else:
                return {"ok": True, "skipped": True, "reason": "inactive"}
        except Exception:
            return {"ok": True, "skipped": True, "reason": "inactive"}
    st = engine._load_state()
    out = step(st, user_id=user_id, force=False)
    if not out.get("skipped"):
        engine._save_state(st)
    return out


def bootstrap_auto() -> dict[str, Any]:
    """Au démarrage API : DayGoal prioritaire, sinon veille."""
    from exploration import engine

    out: dict[str, Any] = {
        "ok": True,
        "started": False,
        "veille": None,
        "day_goal": None,
    }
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
        from world.day_goal import bind_exploration, get_day_goal

        cur = get_day_goal(DEFAULT_USER_ID)
        if cur.get("active"):
            out["day_goal"] = bind_exploration(DEFAULT_USER_ID, cur.get("goal"))
            return out
    except Exception as e:
        out["day_goal_error"] = str(e)[:200]
    try:
        from session.themes import VEILLE_ACTIVE, apply_veille_to_exploration

        if VEILLE_ACTIVE:
            out["veille"] = apply_veille_to_exploration(DEFAULT_USER_ID)
    except Exception as e:
        out["veille_error"] = str(e)[:200]
    return out
