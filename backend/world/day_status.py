"""Lecture déterministe : objectifs du jour + plans HITL en attente."""

from __future__ import annotations

from typing import Any
from core.identity import DEFAULT_USER_ID


def format_day_status(user_id: str = DEFAULT_USER_ID) -> str:
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    lines: list[str] = []

    # Objectifs quotidiens (pack)
    try:
        from world.daily_objectives import pack_goals_for, status as daily_status

        st = daily_status(uid)
        goals = list(st.get("goals") or pack_goals_for() or [])
        open_n = int(st.get("open_plans") or st.get("pending") or 0)
        lines.append("## Objectifs du jour")
        if goals:
            for i, g in enumerate(goals, 1):
                lines.append(f"{i}. {g}")
        else:
            lines.append("(aucun pack chargé)")
        if open_n:
            lines.append(f"Plans encore ouverts liés au pack : {open_n}.")
    except Exception as exc:
        lines.append(f"## Objectifs du jour\n(indisponibles : {exc})")

    # Plans HITL pending
    try:
        from world.plan import list_plans

        listed = list_plans(uid, statut="pending", limit=30)
        plans = list(listed.get("data") or [])
        lines.append("")
        lines.append(f"## Plans HITL en attente ({len(plans)})")
        if not plans:
            lines.append("Aucun plan pending — Suivi → Plans est vide.")
        else:
            for p in plans:
                scen = (p.get("scenario") or "?").upper()
                goal = p.get("goal") or "?"
                steps = p.get("steps") or []
                lines.append(f"- [{scen}] {goal}")
                for s in (steps or [])[:3]:
                    lab = (s or {}).get("label") or (s or {}).get("kind")
                    if lab:
                        lines.append(f"  · {lab}")
    except Exception as exc:
        lines.append(f"\n## Plans HITL\n(indisponibles : {exc})")

    # Mandat de journée (DayGoal)
    try:
        from world.day_goal import day_goal_status

        dg = day_goal_status(uid)
        lines.append("")
        lines.append("## Mandat de journée")
        if dg.get("active"):
            g = dg.get("goal") or {}
            lines.append(f"- {g.get('goal') or '?'}")
            tops = ", ".join(g.get("topics") or [])
            if tops:
                lines.append(f"- Topics : {tops}")
            lines.append(f"- Inbox : {dg.get('opportunity_count') or 0} opportunité(s)")
        else:
            lines.append("(aucun — dis « cherche opportunités freelance »)")
    except Exception as exc:
        lines.append(f"\n## Mandat de journée\n(indisponible : {exc})")

    lines.append("")
    lines.append(
        "Pour avancer : Suivi → Plans (Accepter / Rejeter), "
        "ou Suivi → Tri mail / Codeur selon l’objectif."
    )
    return "\n".join(lines)


def day_status_payload(**extra: Any) -> dict[str, Any]:
    out = {"content": None, "query": None}
    out.update(extra)
    return out
