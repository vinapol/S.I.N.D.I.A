"""Objectifs quotidiens mixtes — business + 1 auto-amélioration Sindia.

Idempotent par jour (état JSON). Crée des world_plans HITL (checklist) et
déclenche la veille marché web une fois/jour. Aucune exécution auto hors
`ensure_world_plan` / seed exploration.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("DAILY_OBJECTIVES_ACTIVE", "1") not in ("", "0", "false", "False")
VEILLE_ACTIVE = os.getenv("VEILLE_MARCHE_ACTIVE", "1") not in (
    "",
    "0",
    "false",
    "False",
)
# Si 1 : ne crée un world_plan HITL que s'il y a du travail détecté
# (checklist JSON toujours remplie). Si 0 : ancien comportement (1 plan / goal).
SIGNAL_GATE = os.getenv("DAILY_OBJECTIVES_SIGNAL_GATE", "1") not in (
    "",
    "0",
    "false",
    "False",
)
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

_STATE_PATH = Path(
    os.getenv("DAILY_OBJECTIVES_STATE")
    or (Path(__file__).resolve().parent.parent / "data" / "daily_objectives.json")
)

BUSINESS_GOALS: list[str] = [
    "Traiter les mails utiles en attente (triage HITL)",
    "Revue agenda du jour",
    "Suivre le pipeline Slack→Codeur (pitches prêts / HITL)",
]

SELF_IMPROVE_GOALS: list[str] = [
    "Valider les relation_candidates pending (dont veille)",
    "Traiter les consolidation_proposals pending",
    "Densifier le graphe Moïse / Techer (faits orphelins / règles)",
]

VEILLE_REVIEW_GOAL = "Revue veille marché (candidates HITL)"


def _today() -> str:
    return date.today().isoformat()


def _load_state() -> dict[str, Any]:
    try:
        raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_state(state: dict[str, Any]) -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def self_improve_goal_for(day: str | None = None) -> str:
    """Rotation circulaire J+0 / J+1 / J+2 selon le jour civil."""
    d = date.fromisoformat(day) if day else date.today()
    idx = d.toordinal() % len(SELF_IMPROVE_GOALS)
    return SELF_IMPROVE_GOALS[idx]


def pack_goals_for(day: str | None = None) -> list[str]:
    goals = list(BUSINESS_GOALS)
    goals.append(self_improve_goal_for(day))
    if VEILLE_ACTIVE:
        goals.append(VEILLE_REVIEW_GOAL)
    return goals


def _slot_value(user_id: str, slot_id: str) -> float:
    """Lecture légère d'un slot DigitalState (0 si indispo)."""
    try:
        from world.digital_state import build_digital_state

        st = build_digital_state(user_id)
        slot = (st.get("slots") or {}).get(slot_id) or {}
        val = slot.get("value")
        return float(val or 0)
    except Exception:
        return 0.0


def _count_codeur_actionable() -> int:
    """Offres Suivi Codeur prêtes (lien) — ignore soft."""
    try:
        from world.slack_codeur import list_codeur_suivi

        out = list_codeur_suivi(include_closed=False) or {}
        rows = out.get("data") if isinstance(out, dict) else out
        n = 0
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            st = str(row.get("status") or "").casefold()
            if st == "soft":
                continue
            if st in {"ready", "error"} or row.get("codeur_url") or row.get("texer_url"):
                n += 1
        return n
    except Exception:
        return 0


def _count_relation_candidates(user_id: str) -> int:
    try:
        from memory.relations_candidates import list_candidates

        out = list_candidates(user_id, statut="pending", limit=1)
        return int(out.get("total") or 0) if out.get("ok") else 0
    except Exception:
        return 0


def _count_consolidation(user_id: str) -> int:
    try:
        from memory.consolidation import list_proposals

        out = list_proposals(user_id, statut="pending", limit=1)
        if not out.get("ok"):
            return 0
        return int(out.get("total") or len(out.get("data") or []) or 0)
    except Exception:
        return 0


def goal_signal(goal: str, user_id: str) -> dict[str, Any]:
    """Décide si un goal du pack mérite un world_plan HITL aujourd'hui."""
    g = (goal or "").casefold()
    if "mails utiles" in g or ("triage" in g and "mail" in g):
        n = int(_slot_value(user_id, "mail.utile_pending"))
        return {"need": n > 0, "signal": n, "kind": "mail_utile"}
    if "agenda" in g:
        n = int(_slot_value(user_id, "agenda.events_today"))
        return {"need": n > 0, "signal": n, "kind": "agenda"}
    if "slack" in g or "codeur" in g:
        n = _count_codeur_actionable()
        return {"need": n > 0, "signal": n, "kind": "codeur"}
    if "consolidation" in g:
        n = _count_consolidation(user_id)
        return {"need": n > 0, "signal": n, "kind": "consolidation"}
    if "relation_candidates" in g or "candidates" in g:
        n = _count_relation_candidates(user_id)
        return {"need": n > 0, "signal": n, "kind": "candidates"}
    if "veille" in g:
        n = _count_relation_candidates(user_id)
        return {"need": n > 0, "signal": n, "kind": "veille"}
    if "densifier" in g or "orphelins" in g:
        # Trop vague pour un plan exécutable → checklist seule
        return {"need": False, "signal": 0, "kind": "checklist_only"}
    return {"need": False, "signal": 0, "kind": "unknown"}


def status(user_id: str | None = None) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    day = _today()
    state = _load_state()
    entry = (state.get("users") or {}).get(uid) or {}
    goals = pack_goals_for(day)
    open_n = count_open_plans(uid, goals)
    return {
        "ok": True,
        "active": ACTIVE,
        "veille_active": VEILLE_ACTIVE,
        "user_id": uid,
        "day": day,
        "ensured_day": entry.get("day"),
        "ensured": entry.get("day") == day,
        "goals": goals,
        "self_improve": self_improve_goal_for(day),
        "open": open_n,
        "plans": entry.get("plans") or [],
        "veille_seeded": bool(entry.get("veille_seeded")),
    }


def count_open_plans(user_id: str, goals: list[str] | None = None) -> int:
    """Nombre de world_plans pending dont le goal est dans le pack du jour."""
    goals = goals or pack_goals_for()
    if not goals:
        return 0
    try:
        from db import get_connection

        conn = get_connection()
        try:
            # lower(goal) IN (…)
            lowers = [g.casefold() for g in goals]
            placeholders = ",".join(["%s"] * len(lowers))
            row = conn.execute(
                f"""
                SELECT COUNT(*) AS n FROM world_plans
                WHERE user_id = %s AND statut = 'pending'
                  AND lower(goal) IN ({placeholders})
                """,
                (user_id, *lowers),
            ).fetchone()
            if not row:
                return 0
            return int(row["n"] if isinstance(row, dict) else row[0] or 0)
        finally:
            conn.close()
    except Exception:
        return 0


def ensure_daily_objectives(
    user_id: str = "",
    *,
    force: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Seed du pack du jour (idempotent). Tool causal safe."""
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not ACTIVE and not force:
        return {"ok": True, "skipped": True, "reason": "inactive"}

    day = _today()
    state = _load_state()
    users = dict(state.get("users") or {})
    entry = dict(users.get(uid) or {})

    if entry.get("day") == day and not force:
        return {
            "ok": True,
            "deduplique": True,
            "day": day,
            "user_id": uid,
            "goals": pack_goals_for(day),
            "plans": entry.get("plans") or [],
            "veille_seeded": bool(entry.get("veille_seeded")),
            "open": count_open_plans(uid),
        }

    # Contrefactuel : « si mails utiles = 0 » avant de seed le pack (lecture seule)
    counterfactual: dict[str, Any] | None = None
    try:
        from world.simulate import simulate_digital

        counterfactual = simulate_digital(
            uid,
            overrides={"mail.utile_pending": 0.0},
            run_event_rules=True,
            run_causal=False,
        )
    except Exception as exc:
        counterfactual = {"ok": False, "error": str(exc)}

    from tools.notify import ensure_world_plan

    goals = pack_goals_for(day)
    plans: list[dict[str, Any]] = []
    checklist: list[dict[str, Any]] = []
    for goal in goals:
        sig = goal_signal(goal, uid)
        item = {
            "goal": goal,
            "need_hitl": bool(sig.get("need")),
            "signal": sig.get("signal"),
            "kind": sig.get("kind"),
        }
        checklist.append(item)
        # Sans gate : ancien comportement. Avec gate : plan seulement si signal.
        if SIGNAL_GATE and not sig.get("need"):
            item["skipped"] = True
            item["reason"] = "no_signal"
            continue
        out = ensure_world_plan(uid, goal=goal)
        plan_row = {
            "goal": goal,
            "ok": bool(out.get("ok")),
            "deduplique": bool(out.get("deduplique")),
            "id": (out.get("data") or {}).get("id")
            if isinstance(out.get("data"), dict)
            else out.get("id"),
            "error": out.get("error"),
            "signal": sig.get("signal"),
            "kind": sig.get("kind"),
        }
        plans.append(plan_row)
        item["plan"] = plan_row

    veille_out: dict[str, Any] | None = None
    veille_seeded = False
    if VEILLE_ACTIVE:
        try:
            from session.themes import apply_veille_to_exploration

            veille_out = apply_veille_to_exploration(uid)
            veille_seeded = bool(veille_out.get("ok"))
        except Exception as exc:
            veille_out = {"ok": False, "error": str(exc)}

    entry = {
        "day": day,
        "ensured_at": datetime.now(timezone.utc).isoformat(),
        "goals": goals,
        "checklist": checklist,
        "plans": plans,
        "signal_gate": SIGNAL_GATE,
        "veille_seeded": veille_seeded,
        "self_improve": self_improve_goal_for(day),
    }
    users[uid] = entry
    state["users"] = users
    _save_state(state)

    open_n = count_open_plans(uid, goals)
    briefing: dict[str, Any] | None = None
    try:
        from world.briefing import announce_daily_pack

        seeds_n = int((veille_out or {}).get("seeds_added") or 0)
        briefing = announce_daily_pack(
            uid,
            goals=goals,
            self_improve=self_improve_goal_for(day),
            veille_seeds=seeds_n,
            open_plans=open_n,
            hitl_created=len(plans),
        )
    except Exception as exc:
        briefing = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "day": day,
        "user_id": uid,
        "goals": goals,
        "checklist": checklist,
        "plans": plans,
        "signal_gate": SIGNAL_GATE,
        "veille": veille_out,
        "veille_seeded": veille_seeded,
        "open": open_n,
        "briefing": briefing,
        "counterfactual": {
            "ok": bool((counterfactual or {}).get("ok")),
            "overrides": {"mail.utile_pending": 0.0},
            "n_event_rules": int(
                ((counterfactual or {}).get("event_rules") or {}).get("n_fired")
                or 0
            ),
            "timeline_n": len((counterfactual or {}).get("timeline") or []),
            "error": (counterfactual or {}).get("error"),
        },
    }
