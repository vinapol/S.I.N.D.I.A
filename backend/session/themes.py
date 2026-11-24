"""Thèmes métier v1 — playbooks organisation / mail / prospection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_PATH = Path(__file__).resolve().parent.parent / "data" / "themes_metier.json"


def load_themes() -> dict[str, Any]:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e), "sujets": [], "playbooks": []}


def themes_status() -> dict[str, Any]:
    data = load_themes()
    return {
        "ok": True,
        "sujets": data.get("sujets") or [],
        "playbooks": data.get("playbooks") or [],
        "path": str(_PATH),
    }


def apply_themes_to_exploration(user_id: str = "moise") -> dict[str, Any]:
    """Pose les sujets d'errance métier (sans démarrer forcément la boucle)."""
    from exploration import engine as exploration_engine

    data = load_themes()
    sujets = list(data.get("sujets") or [])
    st = exploration_engine.set_sujets(sujets)
    return {"ok": True, "sujets": st.get("sujets"), "exploration": st}
