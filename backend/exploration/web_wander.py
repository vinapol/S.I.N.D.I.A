"""Errance web — file de liens désignés + découverte bornée de liens same-host.

Déterministe : lit la page via `read_page`, ingère via `ingest_text`
(source `web:…`), propose des candidates comme Phase 9. Aucun LLM.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

from tools.web_read import read_page
from core.identity import DEFAULT_USER_ID

MAX_FOLLOW = int(os.getenv("WEB_WANDER_FOLLOW", "3"))
MAX_FAITS = int(os.getenv("WEB_WANDER_MAX_FAITS", "40"))
MAX_QUEUE = int(os.getenv("WEB_WANDER_MAX_QUEUE", "50"))
DAILY_MAX = int(os.getenv("WEB_WANDER_DAILY_MAX", "5"))

_VEILLE_SUJETS = frozenset(
    {
        "veille",
        "veille-marche",
        "concurrence",
        "vdsi",
        "codeur",
        "wast-o",
        "zot-si",
        "pme-si",
    }
)

_HREF_RE = re.compile(
    r"""href\s*=\s*["'](https?://[^"'#\s]+|/[^"'#\s]*)["']""",
    re.I,
)
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.I)


def normalize_url(url: str) -> str:
    u = (url or "").strip().rstrip(").,;")
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        if u.lower().startswith("www."):
            u = "https://" + u
        else:
            return ""
    # Drop fragment
    parsed = urlparse(u)
    return parsed._replace(fragment="").geturl()


def extract_urls_from_text(text: str) -> list[str]:
    """URLs explicites dans un message utilisateur."""
    found: list[str] = []
    for m in _URL_RE.findall(text or ""):
        n = normalize_url(m)
        if n and n not in found:
            found.append(n)
    return found


def extract_same_host_links(html_or_text: str, base_url: str, limit: int = MAX_FOLLOW) -> list[str]:
    """Quelques liens same-host pour prolonger l'errance (borné)."""
    host = urlparse(base_url).netloc.lower()
    out: list[str] = []
    for raw in _HREF_RE.findall(html_or_text or ""):
        abs_u = urljoin(base_url, raw)
        n = normalize_url(abs_u)
        if not n:
            continue
        if urlparse(n).netloc.lower() != host:
            continue
        if n == normalize_url(base_url):
            continue
        if n not in out:
            out.append(n)
        if len(out) >= limit:
            break
    return out


def matches_sujets(url: str, text: str, sujets: list[str]) -> bool:
    if not sujets:
        return True
    blob = f"{url}\n{text}".casefold()
    return any(s in blob for s in sujets)


def enqueue_links(state: dict, urls: list[str], *, seed: bool = False) -> int:
    """Ajoute des URLs pending à l'état (dédup, plafond MAX_QUEUE).

    Si l'utilisateur re-colle un seed déjà skipped/failed/done → repasse en pending.
    """
    queue: list[dict] = list(state.get("web_links") or [])
    by_url = {normalize_url(str(e.get("url") or "")): i for i, e in enumerate(queue)}
    added = 0
    for u in urls:
        n = normalize_url(u)
        if not n:
            continue
        if n in by_url:
            if seed:
                i = by_url[n]
                e = queue[i]
                if e.get("statut") != "pending":
                    e["statut"] = "pending"
                    e["seed"] = True
                    e.pop("error", None)
                    e["added_at"] = datetime.now(timezone.utc).isoformat()
                    queue[i] = e
                    added += 1
            continue
        if len(queue) >= MAX_QUEUE:
            break
        queue.append(
            {
                "url": n,
                "statut": "pending",
                "seed": bool(seed),
                "added_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        by_url[n] = len(queue) - 1
        added += 1
    state["web_links"] = queue
    return added


def web_stats(state: dict) -> dict[str, int]:
    queue = state.get("web_links") or []
    pending = sum(1 for e in queue if e.get("statut") == "pending")
    done = sum(1 for e in queue if e.get("statut") == "done")
    failed = sum(1 for e in queue if e.get("statut") == "failed")
    day = _web_day(state)
    return {
        "total": len(queue),
        "pending": pending,
        "done": done,
        "failed": failed,
        "daily_done": int(day.get("done") or 0),
        "daily_max": DAILY_MAX,
    }


def _web_day(state: dict) -> dict:
    """Compteur pages done / jour civil (UTC date)."""
    today = datetime.now(timezone.utc).date().isoformat()
    day = state.get("web_day")
    if not isinstance(day, dict) or day.get("date") != today:
        day = {"date": today, "done": 0}
        state["web_day"] = day
    return day


def daily_budget_reached(state: dict, user_id: str = DEFAULT_USER_ID) -> bool:
    if DAILY_MAX <= 0:
        return False
    # Mandat journée : budget veille ne doit pas stopper la prospection
    try:
        from world.day_goal import get_day_goal

        if get_day_goal(user_id).get("active"):
            day_max = int(os.getenv("DAY_GOAL_WEB_DAILY_MAX", "40") or "40")
            if day_max <= 0:
                return False
            return int(_web_day(state).get("done") or 0) >= day_max
    except Exception:
        pass
    return int(_web_day(state).get("done") or 0) >= DAILY_MAX


def _is_veille_sujets(sujets: list[str] | None) -> bool:
    sset = {s.casefold() for s in (sujets or []) if s}
    return bool(sset & {x.casefold() for x in _VEILLE_SUJETS})


def step_web(
    state: dict,
    *,
    user_id: str = DEFAULT_USER_ID,
    sujets: list[str] | None = None,
    read_fn=None,
    ingest_fn=None,
) -> dict[str, Any]:
    """Explore le prochain lien pending. Mutates `state` (à sauver par l'appelant)."""
    if daily_budget_reached(state, user_id=user_id):
        return {
            "ok": True,
            "completed": False,
            "skipped": True,
            "reason": "daily_max",
            "message": f"Plafond web journalier atteint ({DAILY_MAX}).",
            "web": web_stats(state),
        }

    queue: list[dict] = list(state.get("web_links") or [])
    pending_idx = next(
        (i for i, e in enumerate(queue) if e.get("statut") == "pending"), None
    )
    if pending_idx is None:
        return {
            "ok": True,
            "completed": True,
            "message": "Aucun lien web en attente.",
            "web": web_stats(state),
        }

    entry = queue[pending_idx]
    url = normalize_url(str(entry.get("url") or ""))
    read_fn = read_fn or read_page
    if ingest_fn is None:
        from memory.external_sources import ingest_text as ingest_fn

    page = read_fn(user_id, url)
    if not page.get("ok"):
        entry["statut"] = "failed"
        entry["error"] = page.get("error")
        entry["done_at"] = datetime.now(timezone.utc).isoformat()
        queue[pending_idx] = entry
        state["web_links"] = queue
        hist = list(state.get("web_history") or [])
        hist.append(
            {
                "url": url,
                "time": entry["done_at"],
                "ok": False,
                "error": page.get("error"),
                "facts": 0,
            }
        )
        state["web_history"] = hist[-30:]
        return {
            "ok": False,
            "url": url,
            "error": page.get("error"),
            "web": web_stats(state),
        }

    data = (page.get("data") or [{}])[0]
    text = str(data.get("text") or "")
    title = str(page.get("title") or data.get("title") or "")
    final_url = normalize_url(str(page.get("url") or url))

    sujets_n = [s.casefold() for s in (sujets or []) if s]
    # Les seeds utilisateur passent toujours ; le filtre sujets ne s'applique
    # qu'aux liens découverts (same-host follow).
    if not entry.get("seed") and not matches_sujets(
        final_url, f"{title}\n{text}", sujets_n
    ):
        entry["statut"] = "skipped"
        entry["error"] = "hors sujets désignés"
        entry["done_at"] = datetime.now(timezone.utc).isoformat()
        queue[pending_idx] = entry
        state["web_links"] = queue
        return {
            "ok": True,
            "skipped": True,
            "url": final_url,
            "reason": "hors sujets désignés",
            "web": web_stats(state),
        }

    veille = _is_veille_sujets(sujets_n) or "veille" in sujets_n
    # Préfixe source web:veille: → bloque HITL_AUTO (revue manuelle obligatoire)
    source = f"web:veille:{final_url}" if veille else f"web:{final_url}"
    tags = ["exploration", "web"]
    if veille:
        tags.append("veille")
    if sujets_n:
        tags.extend(sujets_n[:5])
    ingest = ingest_fn(
        user_id=user_id,
        texte=text,
        source=source,
        titre=title or None,
        tags=tags,
        max_faits=MAX_FAITS,
    )
    facts_n = int(ingest.get("faits_count") or 0)

    day = _web_day(state)
    day["done"] = int(day.get("done") or 0) + 1
    state["web_day"] = day
    briefing: dict[str, Any] | None = None
    if veille and daily_budget_reached(state, user_id=user_id):
        try:
            from world.briefing import announce_veille_done

            briefing = announce_veille_done(
                user_id,
                pages=int(day.get("done") or 0),
                max_pages=DAILY_MAX,
            )
        except Exception as exc:
            briefing = {"ok": False, "error": str(exc)}

    # Découverte bornée same-host à partir des URLs présentes dans le texte extrait
    followed = 0
    if MAX_FOLLOW > 0:
        candidates = extract_urls_from_text(text)
        same: list[str] = []
        host = urlparse(final_url).netloc.lower()
        for c in candidates:
            if urlparse(c).netloc.lower() == host and c != final_url:
                same.append(c)
            if len(same) >= MAX_FOLLOW:
                break
        followed = enqueue_links(state, same, seed=False)

    queue = list(state.get("web_links") or [])
    for i, e in enumerate(queue):
        if normalize_url(str(e.get("url") or "")) in {url, final_url} and e.get(
            "statut"
        ) == "pending":
            e["statut"] = "done"
            e["title"] = title
            e["facts"] = facts_n
            e["done_at"] = datetime.now(timezone.utc).isoformat()
            e["ingest_ok"] = bool(ingest.get("ok"))
            e["candidates"] = int(ingest.get("candidates_count") or 0)
            queue[i] = e
            break
    state["web_links"] = queue

    hist = list(state.get("web_history") or [])
    hist.append(
        {
            "url": final_url,
            "title": title,
            "time": datetime.now(timezone.utc).isoformat(),
            "ok": True,
            "facts": facts_n,
            "followed": followed,
        }
    )
    state["web_history"] = hist[-30:]
    state["web_facts_total"] = int(state.get("web_facts_total") or 0) + facts_n

    try:
        from world.day_goal import ingest_page

        ingest_page(
            user_id,
            url=final_url,
            title=title,
            snippet=(text or "")[:280],
        )
    except Exception:
        pass

    out = {
        "ok": True,
        "url": final_url,
        "title": title,
        "facts": facts_n,
        "followed": followed,
        "ingest": {
            k: ingest.get(k)
            for k in ("ok", "error", "faits_count", "candidates_count", "ignores_count")
        },
        "web": web_stats(state),
    }
    if briefing is not None:
        out["briefing"] = briefing
    return out
