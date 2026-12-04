"""Thèmes métier v1 — playbooks organisation / mail / prospection / veille."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_PATH = Path(__file__).resolve().parent.parent / "data" / "themes_metier.json"
_VEILLE_PATH = Path(__file__).resolve().parent.parent / "data" / "veille_marche.json"

VEILLE_ACTIVE = os.getenv("VEILLE_MARCHE_ACTIVE", "1") not in (
    "",
    "0",
    "false",
    "False",
)


def load_themes() -> dict[str, Any]:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e), "sujets": [], "playbooks": []}


def load_veille() -> dict[str, Any]:
    try:
        return json.loads(_VEILLE_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        return {
            "ok": False,
            "error": str(e),
            "sujets": [],
            "seeds": [],
            "mots_cles": [],
        }


def themes_status() -> dict[str, Any]:
    data = load_themes()
    veille = load_veille()
    return {
        "ok": True,
        "sujets": data.get("sujets") or [],
        "playbooks": data.get("playbooks") or [],
        "path": str(_PATH),
        "veille": {
            "active": VEILLE_ACTIVE,
            "sujets": veille.get("sujets") or [],
            "seeds_count": len(veille.get("seeds") or []),
            "path": str(_VEILLE_PATH),
        },
    }


def apply_themes_to_exploration(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Pose les sujets d'errance métier (sans démarrer forcément la boucle)."""
    from exploration import engine as exploration_engine

    data = load_themes()
    sujets = list(data.get("sujets") or [])
    st = exploration_engine.set_sujets(sujets)
    return {"ok": True, "sujets": st.get("sujets"), "exploration": st}


def apply_veille_to_exploration(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Sujets veille + enqueue des seeds URL (errance web bornée)."""
    if not VEILLE_ACTIVE:
        return {"ok": True, "skipped": True, "reason": "inactive"}
    try:
        from world.day_goal import get_day_goal

        if get_day_goal(user_id).get("active"):
            return {"ok": True, "skipped": True, "reason": "day_goal_active"}
    except Exception:
        pass

    from exploration import engine as exploration_engine

    data = load_veille()
    if data.get("ok") is False and data.get("error"):
        return {"ok": False, "error": data.get("error")}

    sujets = [str(s).strip() for s in (data.get("sujets") or []) if str(s).strip()]
    # Garder aussi les sujets métier de base pour ne pas perdre le filtre chat
    metier = load_themes().get("sujets") or []
    merged = list(dict.fromkeys([*sujets, *[str(s) for s in metier if s]]))

    st = exploration_engine.set_sujets(merged)

    urls: list[str] = []
    for item in data.get("seeds") or []:
        if isinstance(item, str):
            u = item.strip()
        elif isinstance(item, dict):
            u = str(item.get("url") or "").strip()
        else:
            u = ""
        if u:
            urls.append(u)

    links = exploration_engine.add_web_links(urls, start_if_idle=True) if urls else st
    return {
        "ok": True,
        "sujets": merged,
        "seeds_added": links.get("links_added", 0) if urls else 0,
        "seeds": urls,
        "mots_cles": data.get("mots_cles") or [],
        "ancrage_symboles": data.get("ancrage_symboles") or [],
        "exploration": links if urls else st,
    }
