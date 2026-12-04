"""DayGoal — mandat de journée pour l'agent autonome.

Un but actif pilote l'exploration (sujets + seed search) et remplit
une OpportunityInbox. Incrémentable sans tout recommencer.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_DATA = Path(os.getenv("SINDIA_DATA_DIR") or (_BACKEND / "data"))
_STATE_PATH = _DATA / "day_goals.json"

MAX_OPPORTUNITIES = int(os.getenv("DAY_GOAL_MAX_OPPS", "80") or "80")
MAX_TOPICS = 24


def _today() -> str:
    try:
        from core.horloge import maintenant

        return maintenant().date().isoformat()
    except Exception:
        return date.today().isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load() -> dict[str, Any]:
    _DATA.mkdir(parents=True, exist_ok=True)
    if _STATE_PATH.exists():
        try:
            raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
    return {"users": {}}


def _save(state: dict[str, Any]) -> None:
    try:
        _DATA.mkdir(parents=True, exist_ok=True)
        _STATE_PATH.write_text(
            json.dumps(state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def _uid(user_id: str | None) -> str:
    return (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _norm_topics(items: list[str] | None) -> list[str]:
    out: list[str] = []
    for s in items or []:
        t = " ".join(str(s).strip().split())
        if len(t) < 2:
            continue
        if t.casefold() not in {x.casefold() for x in out}:
            out.append(t[:80])
        if len(out) >= MAX_TOPICS:
            break
    return out


def _detect_kind(goal: str) -> str:
    g = goal or ""
    if re.search(
        r"(?i)\b(?:freelance|mission|contrat|prospection|malt|codeur|"
        r"opportunité|opportunite|appel\s+d['’]offres?)\b",
        g,
    ):
        return "freelance_search"
    if re.search(r"(?i)\b(?:veille|benchmark|concurren)\b", g):
        return "veille"
    return "generic"


def _topics_from_goal(goal: str, kind: str) -> list[str]:
    g = (goal or "").strip()
    # Retirer verbes d'orchestration
    cleaned = re.sub(
        r"(?i)^\s*(?:cherche|chercher|trouve|trouver|passe\s+(?:ta|la)\s+journ[eé]e|"
        r"occupe[- ]toi|fais|surveille|prospecte|prospecter)\s+"
        r"(?:moi\s+)?(?:des?\s+|les?\s+|de\s+(?:la\s+|l['’])?)?",
        "",
        g,
    )
    cleaned = re.sub(
        r"(?i)\b(?:toute\s+la\s+journ[eé]e|en\s+continu|aujourd['’]hui|"
        r"sur\s+le\s+web|pour\s+moi)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ?.!,;:")
    topics = _norm_topics([cleaned] if cleaned else [])
    if kind == "freelance_search":
        extras = [
            "mission freelance",
            "contrat freelance développement",
            "offre freelance France",
        ]
        if re.search(r"(?i)\breact\b", g):
            extras.insert(0, "mission freelance React")
        if re.search(r"(?i)\bpython\b", g):
            extras.insert(0, "mission freelance Python")
        if re.search(r"(?i)\bmalt\b", g):
            extras.insert(0, "Malt freelance")
        if re.search(r"(?i)\bcodeur\b", g):
            extras.insert(0, "Codeur.com projet")
        topics = _norm_topics(topics + extras)
    if not topics:
        topics = ["freelance prospection développement"]
    return topics


def get_day_goal(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Retourne le DayGoal actif du jour (ou le dernier actif)."""
    uid = _uid(user_id)
    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    goal = bucket.get("active")
    if not isinstance(goal, dict):
        return {"ok": True, "active": False, "goal": None, "user_id": uid}
    # Nouveau jour → archiver si pas explicitement multi-day
    if goal.get("day") != _today() and goal.get("status") == "active":
        if not goal.get("carry"):
            goal = dict(goal)
            goal["status"] = "expired"
            hist = list(bucket.get("history") or [])
            hist.append(goal)
            bucket["history"] = hist[-20:]
            bucket["active"] = None
            st.setdefault("users", {})[uid] = bucket
            _save(st)
            return {"ok": True, "active": False, "goal": None, "expired": goal, "user_id": uid}
    return {
        "ok": True,
        "active": goal.get("status") == "active",
        "goal": goal,
        "user_id": uid,
        "opportunities": list(bucket.get("opportunities") or [])[-20:],
        "opportunity_count": len(bucket.get("opportunities") or []),
    }


def set_day_goal(
    user_id: str = DEFAULT_USER_ID,
    *,
    goal: str | None = None,
    content: str | None = None,
    topics: list[str] | None = None,
    kind: str | None = None,
    bind: bool = True,
    **_extra,
) -> dict[str, Any]:
    """Crée / remplace le mandat du jour et branche l'exploration."""
    del _extra
    uid = _uid(user_id)
    text = (goal or content or "").strip()
    if len(text) < 3:
        return {"ok": False, "error": "objectif de journée trop court"}

    k = (kind or "").strip() or _detect_kind(text)
    tops = _norm_topics(topics) if topics else _topics_from_goal(text, k)

    entry = {
        "id": str(uuid4()),
        "user_id": uid,
        "day": _today(),
        "goal": text[:400],
        "kind": k,
        "topics": tops,
        "status": "active",
        "created_at": _now(),
        "updated_at": _now(),
        "increments": [],
        "stats": {"queries": 0, "hits": 0, "retained": 0, "pages_read": 0},
        "carry": False,
    }

    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    prev = bucket.get("active")
    if isinstance(prev, dict) and prev.get("status") == "active":
        prev = dict(prev)
        prev["status"] = "replaced"
        hist = list(bucket.get("history") or [])
        hist.append(prev)
        bucket["history"] = hist[-20:]
        # conserver inbox du jour si même kind
        if prev.get("day") != _today():
            bucket["opportunities"] = []

    bucket["active"] = entry
    bucket.setdefault("opportunities", [])
    st.setdefault("users", {})[uid] = bucket
    _save(st)

    bound = None
    if bind:
        bound = bind_exploration(uid, entry)

    return {
        "ok": True,
        "active": True,
        "goal": entry,
        "exploration": bound,
        "reply": (
            f"Mandat du jour posé : « {entry['goal'][:120]} ». "
            f"Je cherche en continu sur : {', '.join(tops[:5])}. "
            "Dis « ajoute … » pour incrémenter, ou « statut mandat » pour l'inbox."
        ),
    }


def increment_day_goal(
    user_id: str = DEFAULT_USER_ID,
    *,
    content: str | None = None,
    query: str | None = None,
    topics: list[str] | None = None,
    **_extra,
) -> dict[str, Any]:
    """Affine le mandat actif (topics / critères) sans reset."""
    del _extra
    uid = _uid(user_id)
    cur = get_day_goal(uid)
    if not cur.get("active") or not isinstance(cur.get("goal"), dict):
        return {
            "ok": False,
            "error": "aucun mandat actif — pose d'abord un objectif de journée",
        }
    goal = dict(cur["goal"])
    text = (content or query or "").strip()
    added: list[str] = list(topics or [])
    if text:
        # « ajoute Malt / focus React / recentre sur … »
        m = re.search(
            r"(?i)\b(?:ajoute|ajout(?:er)?|focus|recentre|inclus|inclure|"
            r"aussi|plut[oô]t)\s+(?:sur\s+|de\s+|du\s+|des\s+)?"
            r"(.+)$",
            text,
        )
        chunk = (m.group(1) if m else text).strip().rstrip(".!?")
        parts = [
            p.strip()
            for p in re.split(r"[,;/]| et ", chunk)
            if p.strip() and len(p.strip()) > 1
        ]
        added.extend(parts)
    added = _norm_topics(added)
    if not added:
        return {"ok": False, "error": "rien à ajouter — précise un sujet / source"}

    merged = _norm_topics(list(goal.get("topics") or []) + added)
    goal["topics"] = merged
    goal["updated_at"] = _now()
    goal.setdefault("increments", []).append(
        {"at": _now(), "added": added, "raw": text[:200]}
    )
    goal["increments"] = goal["increments"][-30:]

    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    bucket["active"] = goal
    st.setdefault("users", {})[uid] = bucket
    _save(st)

    bound = bind_exploration(uid, goal)
    return {
        "ok": True,
        "active": True,
        "goal": goal,
        "added": added,
        "exploration": bound,
        "reply": (
            f"Mandat incrémenté (+{', '.join(added[:5])}). "
            f"Topics actifs : {', '.join(merged[:8])}."
        ),
    }


def pause_day_goal(user_id: str = DEFAULT_USER_ID, **_extra) -> dict[str, Any]:
    del _extra
    uid = _uid(user_id)
    cur = get_day_goal(uid)
    if not cur.get("goal"):
        return {"ok": False, "error": "aucun mandat"}
    goal = dict(cur["goal"])
    goal["status"] = "paused"
    goal["updated_at"] = _now()
    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    bucket["active"] = goal
    st.setdefault("users", {})[uid] = bucket
    _save(st)
    return {"ok": True, "goal": goal, "reply": "Mandat en pause."}


def resume_day_goal(user_id: str = DEFAULT_USER_ID, **_extra) -> dict[str, Any]:
    del _extra
    uid = _uid(user_id)
    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    goal = bucket.get("active")
    if not isinstance(goal, dict):
        return {"ok": False, "error": "aucun mandat"}
    goal = dict(goal)
    goal["status"] = "active"
    goal["day"] = _today()
    goal["updated_at"] = _now()
    bucket["active"] = goal
    st.setdefault("users", {})[uid] = bucket
    _save(st)
    bound = bind_exploration(uid, goal)
    return {
        "ok": True,
        "goal": goal,
        "exploration": bound,
        "reply": "Mandat repris — exploration recentrée.",
    }


def bind_exploration(user_id: str, goal: dict[str, Any] | None = None) -> dict[str, Any]:
    """Force sujets + démarre, libère la file web et le budget du jour."""
    uid = _uid(user_id)
    if goal is None:
        cur = get_day_goal(uid)
        goal = cur.get("goal") if cur.get("active") else None
    if not isinstance(goal, dict):
        return {"ok": False, "error": "pas de goal"}
    topics = list(goal.get("topics") or [])
    try:
        from exploration import engine

        st = engine.focus_day_goal(topics)
        return {"ok": True, **st}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def active_topics(user_id: str = DEFAULT_USER_ID) -> list[str]:
    cur = get_day_goal(user_id)
    if cur.get("active") and isinstance(cur.get("goal"), dict):
        return list(cur["goal"].get("topics") or [])
    return []


def _bump_stats(uid: str, **deltas: int) -> None:
    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    goal = bucket.get("active")
    if not isinstance(goal, dict) or goal.get("status") != "active":
        return
    goal = dict(goal)
    stats = dict(goal.get("stats") or {})
    for k, v in deltas.items():
        stats[k] = int(stats.get(k) or 0) + int(v)
    goal["stats"] = stats
    goal["updated_at"] = _now()
    bucket["active"] = goal
    st.setdefault("users", {})[uid] = bucket
    _save(st)


def ingest_seed_hits(
    user_id: str,
    *,
    queries: list[str] | None = None,
    hits: list[dict] | None = None,
    retained_urls: list[str] | None = None,
) -> dict[str, Any]:
    """Appelé après un tick search_seed — alimente l'inbox."""
    uid = _uid(user_id)
    cur = get_day_goal(uid)
    if not cur.get("active"):
        return {"ok": True, "skipped": True, "reason": "no_day_goal"}

    added = 0
    for h in hits or []:
        if not isinstance(h, dict):
            continue
        url = (h.get("url") or "").strip()
        if not url:
            continue
        if add_opportunity(
            uid,
            title=str(h.get("title") or url)[:160],
            url=url,
            snippet=str(h.get("snippet") or "")[:280],
            source="search_seed",
            query=(queries or [None])[0],
            score=float(h.get("score") or 0.5),
        ).get("added"):
            added += 1
    # URLs retenues sans hit dict
    known = {(h.get("url") or "") for h in (hits or []) if isinstance(h, dict)}
    for url in retained_urls or []:
        if url in known:
            continue
        if add_opportunity(
            uid,
            title=url,
            url=url,
            snippet="",
            source="search_seed",
            score=0.4,
        ).get("added"):
            added += 1

    _bump_stats(
        uid,
        queries=len(queries or []),
        hits=len(hits or []),
        retained=len(retained_urls or []),
    )
    return {"ok": True, "added": added}


def ingest_page(
    user_id: str,
    *,
    url: str,
    title: str | None = None,
    snippet: str | None = None,
) -> dict[str, Any]:
    uid = _uid(user_id)
    cur = get_day_goal(uid)
    if not cur.get("active"):
        return {"ok": True, "skipped": True}
    out = add_opportunity(
        uid,
        title=(title or url)[:160],
        url=url,
        snippet=(snippet or "")[:280],
        source="web_wander",
        score=0.7,
    )
    _bump_stats(uid, pages_read=1)
    return out


def add_opportunity(
    user_id: str,
    *,
    title: str,
    url: str,
    snippet: str = "",
    source: str = "manual",
    query: str | None = None,
    score: float = 0.5,
) -> dict[str, Any]:
    uid = _uid(user_id)
    url_n = (url or "").strip()
    if not url_n.startswith("http"):
        return {"ok": False, "added": False, "error": "url invalide"}

    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    opps = list(bucket.get("opportunities") or [])
    for o in opps:
        if (o.get("url") or "").rstrip("/") == url_n.rstrip("/"):
            return {"ok": True, "added": False, "deduplique": True, "id": o.get("id")}

    entry = {
        "id": str(uuid4()),
        "title": (title or url_n)[:160],
        "url": url_n,
        "snippet": (snippet or "")[:280],
        "source": source,
        "query": query,
        "score": round(float(score), 3),
        "at": _now(),
        "day": _today(),
        "status": "new",
    }
    opps.append(entry)
    bucket["opportunities"] = opps[-MAX_OPPORTUNITIES:]
    st.setdefault("users", {})[uid] = bucket
    _save(st)
    return {"ok": True, "added": True, "id": entry["id"], "opportunity": entry}


def _format_opportunities_report(
    rows: list[dict[str, Any]],
    *,
    goal_label: str | None = None,
    stats: dict[str, Any] | None = None,
    limit: int = 12,
) -> str:
    """Narration lisible du retour de recherche (mandat)."""
    lines: list[str] = []
    if goal_label:
        lines.append(f"Retour recherche — mandat « {goal_label[:100]} ».")
    else:
        lines.append("Retour recherche — inbox du mandat.")
    st = stats or {}
    lines.append(
        f"{len(rows)} opportunité(s) "
        f"(queries={st.get('queries', 0)}, hits={st.get('hits', 0)}, "
        f"pages={st.get('pages_read', 0)})."
    )
    if not rows:
        lines.append("Inbox vide pour l'instant — le worker cherche encore.")
        return "\n".join(lines)
    for i, o in enumerate(rows[: max(1, limit)], 1):
        title = str(o.get("title") or o.get("url") or "?")[:100]
        score = o.get("score")
        url = str(o.get("url") or "").strip()
        score_s = f" · score {score}" if score is not None else ""
        lines.append(f"{i}. {title}{score_s}")
        if url:
            lines.append(f"   {url}")
    if len(rows) > limit:
        lines.append(f"… +{len(rows) - limit} autres dans l'inbox.")
    return "\n".join(lines)


def list_day_opportunities(
    user_id: str = DEFAULT_USER_ID,
    *,
    limit: int | None = 20,
    status: str | None = None,
    **_extra,
) -> dict[str, Any]:
    del _extra
    uid = _uid(user_id)
    st = _load()
    bucket = (st.get("users") or {}).get(uid) or {}
    rows = list(bucket.get("opportunities") or [])
    if status:
        rows = [r for r in rows if r.get("status") == status]
    rows = sorted(rows, key=lambda r: float(r.get("score") or 0), reverse=True)
    try:
        lim = int(limit) if limit is not None else 20
    except (TypeError, ValueError):
        lim = 20
    cur = get_day_goal(uid)
    goal = cur.get("goal") if cur.get("active") else None
    sample = rows[: max(1, min(lim, 50))]
    return {
        "ok": True,
        "count": len(rows),
        "data": sample,
        "goal": goal,
        "reply": _format_opportunities_report(
            rows,
            goal_label=(goal or {}).get("goal") if isinstance(goal, dict) else None,
            stats=(goal or {}).get("stats") if isinstance(goal, dict) else None,
            limit=min(12, max(1, lim)),
        ),
    }


def day_goal_status(user_id: str = DEFAULT_USER_ID, **_extra) -> dict[str, Any]:
    del _extra
    cur = get_day_goal(user_id)
    inbox = list_day_opportunities(user_id, limit=12)
    goal = cur.get("goal")
    if not cur.get("active") or not goal:
        return {
            "ok": True,
            "active": False,
            "reply": "Aucun mandat de journée actif.",
            "opportunities": inbox.get("data") or [],
        }
    stats = goal.get("stats") or {}
    n = inbox.get("count") or 0
    reply = _format_opportunities_report(
        list(inbox.get("data") or []),
        goal_label=str(goal.get("goal") or ""),
        stats=stats,
        limit=12,
    )
    # Préfixe statut court
    tops = ", ".join(goal.get("topics") or [])[:120]
    reply = (
        f"Mandat actif ({goal.get('kind')}) · topics : {tops}.\n"
        f"Inbox totale : {n}.\n"
        f"{reply}"
    )
    return {
        "ok": True,
        "active": True,
        "goal": goal,
        "opportunities": inbox.get("data") or [],
        "opportunity_count": n,
        "reply": reply,
    }


def announce_day_goal_research(
    user_id: str = DEFAULT_USER_ID,
    *,
    force: bool = True,
    limit: int = 12,
) -> dict[str, Any]:
    """Pousse le retour de recherche (toast + TTS + pending chat)."""
    st = day_goal_status(user_id)
    if not st.get("active"):
        return {"ok": False, "error": "aucun mandat actif", **st}
    text = str(st.get("reply") or "").strip()
    if len(text) < 8:
        return {"ok": False, "error": "rapport vide", **st}
    try:
        from world.briefing import announce

        briefing = announce(
            user_id,
            text,
            kind="day_goal_research",
            title="Retour recherche freelance",
            force=force,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": text, **st}
    return {
        "ok": bool(briefing.get("ok", True)),
        "reply": text,
        "briefing": briefing,
        "opportunity_count": st.get("opportunity_count"),
        "opportunities": (st.get("opportunities") or [])[:limit],
    }
