"""Couche décision — E[U] = P·U − (1−P)·C sur coups légaux.

Le graphe / pipelines filtrent l'espace. Ici on classe, on exécute le top-1
(safe / HITL), et on **écrit dans le chat** un message humain quand
l'espérance le justifie. Pas de mail automatique.

Réf. docs/later-decision-layer.md
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from core.identity import DEFAULT_USER_ID
from world.eu import attach_eu, expected_utility

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)
TJM = float(os.getenv("MOISE_TJM") or os.getenv("SLACK_CODEUR_TJM") or "200")
# Score minimal pour proposer un coup (sinon « rien à prioriser »)
SCORE_THRESHOLD = float(os.getenv("DECISION_SCORE_THRESHOLD") or "0.35")
# Messages autonomes → chat (pas mail). Toast optionnel.
DECIDE_AUTO_MESSAGE = os.getenv("DECIDE_AUTO_MESSAGE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
DECIDE_CHAT_TOAST = os.getenv("DECIDE_CHAT_TOAST", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)

def _parse_ts(raw: Any) -> float:
    if not raw:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        # Fraîcheur : 1.0 si < 6h, décroît jusqu'à 0.2 à 7j
        return max(0.2, min(1.0, 1.0 - (age_h / (24 * 7)) * 0.8))
    except Exception:
        return 0.4


def _eu_codeur_row(row: dict[str, Any]) -> dict[str, float]:
    """P(succès) ≈ statut×fraîcheur×fit ; U ≈ budget/jours·TJM ; C = temps perdu."""
    status = str(row.get("status") or "").casefold()
    p_status = {
        "ready": 0.85,
        "soft": 0.55,
        "error": 0.15,
        "closed": 0.0,
    }.get(status, 0.4)
    fresh = _parse_ts(row.get("updated_at") or row.get("created_at"))
    days = float(row.get("days") or row.get("jh") or 0) or 0.0
    budget = float(row.get("budget") or 0) or (days * TJM if days else TJM)
    title = str(row.get("title") or "").casefold()
    fit = 1.1 if any(
        k in title for k in ("react", "api", "python", "fullstack", "mobile", "next")
    ) else 1.0
    p = min(1.0, p_status * (0.5 + 0.5 * fresh) * fit)
    utility = float(budget)
    cost = TJM * 0.25  # ~2h perdues si faux positif
    return expected_utility(p=p, utility=utility, cost=cost)


def _score_codeur_row(row: dict[str, Any]) -> float:
    """Compat tests : score ∈ [0,1] dérivé de E[U]."""
    d = _eu_codeur_row(row)
    return round(min(1.0, max(0.0, 0.5 + float(d["eu"]) / (TJM * 5))), 4)


def _slot_value(slots: dict[str, Any], slot_id: str) -> float:
    raw = (slots or {}).get(slot_id) or {}
    if isinstance(raw, dict):
        try:
            return float(raw.get("value") or 0)
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def digital_snapshot(user_id: str) -> dict[str, Any]:
    """Snapshot compact DigitalState pour DecideNext / ranking."""
    out: dict[str, Any] = {
        "mail.utile_pending": 0.0,
        "agenda.events_today": 0.0,
        "sindia.daily_objectives_open": 0.0,
        "codeur_actionable": 0,
    }
    try:
        from world.digital_state import build_digital_state

        st = build_digital_state(user_id)
        slots = st.get("slots") or {}
        out["mail.utile_pending"] = _slot_value(slots, "mail.utile_pending")
        out["agenda.events_today"] = _slot_value(slots, "agenda.events_today")
        out["sindia.daily_objectives_open"] = _slot_value(
            slots, "sindia.daily_objectives_open"
        )
        out["schema_version"] = st.get("schema_version")
    except Exception as exc:
        out["error"] = str(exc)[:120]
    try:
        from world.slack_codeur import list_codeur_suivi

        rows = (list_codeur_suivi(include_closed=False) or {}).get("data") or []
        n = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            st = str(row.get("status") or "").casefold()
            if st == "soft":
                continue
            if st in {"ready", "error"} or row.get("codeur_url") or row.get("texer_url"):
                n += 1
        out["codeur_actionable"] = n
    except Exception:
        pass
    return out


def pack_context(user_id: str) -> dict[str, Any]:
    """Contexte pack du jour + slots pour calibrer E[U]."""
    goals: list[str] = []
    ensured = False
    open_n = 0
    day: str | None = None
    checklist: list[dict[str, Any]] = []
    try:
        from world.daily_objectives import pack_goals_for, status as daily_status

        st = daily_status(user_id)
        goals = list(st.get("goals") or pack_goals_for() or [])
        ensured = bool(st.get("ensured"))
        open_n = int(st.get("open") or 0)
        day = st.get("day")
        checklist = list(st.get("plans") or [])
    except Exception:
        try:
            from world.daily_objectives import pack_goals_for

            goals = list(pack_goals_for() or [])
        except Exception:
            goals = []

    slots = digital_snapshot(user_id)
    goals_cf = {g.casefold() for g in goals if g}
    mail_n = float(slots.get("mail.utile_pending") or 0)
    agenda_n = float(slots.get("agenda.events_today") or 0)
    pack_open = float(slots.get("sindia.daily_objectives_open") or 0) or float(
        open_n
    )
    codeur_n = int(slots.get("codeur_actionable") or 0)
    has_pack_work = (
        open_n > 0
        or pack_open > 0
        or mail_n > 0
        or agenda_n > 0
        or codeur_n > 0
    )
    return {
        "goals": goals,
        "goals_cf": goals_cf,
        "ensured": ensured,
        "open": open_n,
        "day": day,
        "checklist": checklist,
        "slots": slots,
        "has_pack_work": has_pack_work,
    }


def ensure_daily_pack(user_id: str) -> dict[str, Any]:
    """Seed idempotent du pack du jour si pas encore ensured."""
    try:
        from world.daily_objectives import (
            ensure_daily_objectives,
            status as daily_status,
        )

        st = daily_status(user_id)
        if st.get("ensured"):
            return {
                "ok": True,
                "deduplique": True,
                "ensured": True,
                "day": st.get("day"),
                "open": st.get("open"),
            }
        return ensure_daily_objectives(user_id)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160]}


def _goal_in_pack(goal: str, ctx: dict[str, Any] | None) -> bool:
    if not ctx:
        return False
    g = (goal or "").casefold().strip()
    if not g:
        return False
    goals_cf = ctx.get("goals_cf") or set()
    if g in goals_cf:
        return True
    # match partiel (plan pending vs libellé pack)
    return any(g == pg or g in pg or pg in g for pg in goals_cf)


def _pack_pending_goals(moves: list[dict[str, Any]], ctx: dict[str, Any]) -> set[str]:
    """Goals du pack déjà couverts par un plan pending (review)."""
    out: set[str] = set()
    for m in moves:
        if m.get("kind") != "plan":
            continue
        goal = str(m.get("goal") or "")
        if _goal_in_pack(goal, ctx):
            out.add(goal.casefold())
    return out


def _eu_mail_utile(
    item: dict[str, Any],
    *,
    ctx: dict[str, Any] | None = None,
    prefer_pack_review: bool = False,
) -> dict[str, float]:
    fresh = _parse_ts(item.get("date") or item.get("internalDate"))
    subj = str(item.get("subject") or item.get("title") or "").casefold()
    from_ = str(item.get("from") or "").casefold()
    biz = any(
        k in subj or k in from_
        for k in ("devis", "facture", "mission", "projet", "rdv", "contrat")
    )
    p = min(1.0, 0.35 + 0.45 * fresh + (0.2 if biz else 0.0))
    utility = 80.0 if biz else 40.0
    cost = 15.0  # bruit / temps lecture
    slots = (ctx or {}).get("slots") or {}
    mail_n = float(slots.get("mail.utile_pending") or 0)
    if mail_n > 0:
        p = min(1.0, max(p, 0.55 + 0.05 * min(mail_n, 6)))
        utility = max(utility, 55.0 + 12.0 * min(mail_n, 5))
    # Préférer revoir le plan pack déjà pending plutôt que recrear
    if prefer_pack_review:
        utility *= 0.55
        cost += 12.0
        p = min(p, 0.45)
    return expected_utility(p=p, utility=utility, cost=cost)


def _score_mail_utile(
    item: dict[str, Any],
    *,
    ctx: dict[str, Any] | None = None,
    prefer_pack_review: bool = False,
) -> float:
    d = _eu_mail_utile(item, ctx=ctx, prefer_pack_review=prefer_pack_review)
    return round(min(1.0, max(0.0, 0.5 + float(d["eu"]) / 160.0)), 4)


def _eu_plan(
    plan: dict[str, Any],
    *,
    ctx: dict[str, Any] | None = None,
) -> dict[str, float]:
    fresh = _parse_ts(plan.get("created_at") or plan.get("updated_at"))
    goal = str(plan.get("goal") or "").casefold()
    prio = any(
        k in goal for k in ("codeur", "mail", "prospect", "facture", "lead")
    )
    pack_hit = _goal_in_pack(goal, ctx)
    p = min(1.0, 0.4 + 0.4 * fresh + (0.15 if prio else 0.0))
    utility = 60.0 if prio else 35.0
    cost = 10.0
    if pack_hit:
        p = min(1.0, p + 0.2)
        utility = max(utility, 95.0)
        cost = 6.0  # revue d'un plan existant = moins cher que recrear
        slots = (ctx or {}).get("slots") or {}
        if "mail" in goal or "triage" in goal:
            n = float(slots.get("mail.utile_pending") or 0)
            if n > 0:
                utility = max(utility, 85.0 + 18.0 * min(n, 6))
                p = min(1.0, max(p, 0.8))
        elif "agenda" in goal:
            n = float(slots.get("agenda.events_today") or 0)
            if n > 0:
                utility = max(utility, 70.0 + 10.0 * min(n, 5))
                p = min(1.0, max(p, 0.7))
        elif "codeur" in goal or "slack" in goal:
            n = float(slots.get("codeur_actionable") or 0)
            if n > 0:
                utility = max(utility, 80.0 + 15.0 * min(n, 4))
                p = min(1.0, max(p, 0.75))
        elif (ctx or {}).get("has_pack_work"):
            utility = max(utility, 75.0)
    return expected_utility(p=p, utility=utility, cost=cost)


def _score_plan(
    plan: dict[str, Any],
    *,
    ctx: dict[str, Any] | None = None,
) -> float:
    d = _eu_plan(plan, ctx=ctx)
    return round(min(1.0, max(0.0, 0.5 + float(d["eu"]) / 120.0)), 4)


def collect_legal_moves(user_id: str | None = None) -> list[dict[str, Any]]:
    """Coups déjà filtrés par les pipelines (légaux) — pas de LLM."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    moves: list[dict[str, Any]] = []
    ctx = pack_context(uid)
    pack_work = bool(ctx.get("has_pack_work"))

    # 1) Suivi Codeur ouvert
    try:
        from world.slack_codeur import list_codeur_suivi

        out = list_codeur_suivi(include_closed=False) or {}
        rows = out.get("data") if isinstance(out, dict) else out
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            st_suivi = str(row.get("statut") or "").casefold()
            if st_suivi in {"closed", "done"}:
                continue
            status = str(row.get("status") or "").casefold()
            # soft = signal IT sans lien → pas de plan HITL / DecideNext
            if status == "soft":
                continue
            has_link = bool(row.get("codeur_url") or row.get("texer_url"))
            if status not in {"ready", "error"} and not has_link:
                continue
            # Normaliser pour le scoreur
            scored_row = {
                **row,
                "status": row.get("status") or ("ready" if has_link else "soft"),
            }
            detail = _eu_codeur_row(scored_row)
            moves.append(
                attach_eu(
                    {
                        "kind": "codeur",
                        "id": row.get("id") or row.get("codeur_url") or row.get("title"),
                        "title": row.get("title") or "Offre Codeur",
                        "score": _score_codeur_row(scored_row),
                        "ref": row.get("codeur_url") or row.get("texer_url"),
                        "payload": row,
                        "action": "ensure_world_plan",
                        "goal": f"Traiter offre Codeur : {(row.get('title') or '')[:80]}",
                    },
                    detail,
                )
            )
    except Exception:
        pass

    # 2) Plans HITL pending (boost si goal ∈ pack du jour)
    try:
        from db import get_connection

        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT id, goal, created_at, updated_at, statut
                FROM world_plans
                WHERE user_id = %s AND statut = 'pending'
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (uid,),
            ).fetchall()
            for r in rows or []:
                row = dict(r) if not isinstance(r, dict) else r
                detail = _eu_plan(row, ctx=ctx)
                moves.append(
                    attach_eu(
                        {
                            "kind": "plan",
                            "id": row.get("id"),
                            "title": row.get("goal") or "Plan HITL",
                            "score": _score_plan(row, ctx=ctx),
                            "ref": row.get("id"),
                            "payload": row,
                            "action": "review_plan",
                            "goal": row.get("goal"),
                            "pack": _goal_in_pack(str(row.get("goal") or ""), ctx),
                        },
                        detail,
                    )
                )
        finally:
            conn.close()
    except Exception:
        pass

    pack_pending = _pack_pending_goals(moves, ctx)
    prefer_pack_mail = any("mail" in g or "triage" in g for g in pack_pending)

    # 3) Mails utiles en file triage (état)
    try:
        from session.mail_triage import list_pending

        out = list_pending(uid, limit=15) or {}
        items = out.get("data") or out.get("items") or []
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or item.get("label") or "").casefold()
            if kind and "utile" not in kind and kind not in {"useful", "ok"}:
                # garder aussi les pending génériques sans label pub
                if "pub" in kind or "promo" in kind:
                    continue
            detail = _eu_mail_utile(
                item, ctx=ctx, prefer_pack_review=prefer_pack_mail
            )
            moves.append(
                attach_eu(
                    {
                        "kind": "mail_utile",
                        "id": item.get("id") or item.get("thread_id"),
                        "title": item.get("subject") or item.get("title") or "Mail utile",
                        "score": _score_mail_utile(
                            item, ctx=ctx, prefer_pack_review=prefer_pack_mail
                        ),
                        "ref": item.get("id"),
                        "payload": item,
                        "action": "ensure_world_plan",
                        "goal": f"Traiter mail utile : {(item.get('subject') or item.get('title') or '')[:80]}",
                    },
                    detail,
                )
            )
    except Exception:
        pass

    # 4) Opérateurs d'état DigitalState en attente HITL (P2)
    try:
        from world.ops import list_pending_ops, ops_enabled

        if ops_enabled():
            pending = list_pending_ops(uid)
            for entry in pending.get("data") or []:
                op = entry.get("op") or {}
                sid = str(op.get("slot_id") or "")
                detail = expected_utility(p=0.55, utility=40.0, cost=8.0)
                moves.append(
                    attach_eu(
                        {
                            "kind": "state_op",
                            "id": op.get("op_id"),
                            "title": (
                                f"Op {op.get('kind')} → {sid}"
                                + (f" ({op.get('reason')})" if op.get("reason") else "")
                            )[:120],
                            "score": 0.5,
                            "ref": op.get("op_id"),
                            "payload": entry,
                            "action": "review_state_op",
                            "goal": op.get("reason") or sid,
                        },
                        detail,
                    )
                )
    except Exception:
        pass

    # 5) Mandat de journée (DayGoal) — seed / inbox / exploration éteinte
    # Si le pack a du vrai travail (slots / open), on abaisse les scores fixes day_goal.
    try:
        from world.day_goal import day_goal_status, list_day_opportunities

        dg = day_goal_status(uid)
        if dg.get("active"):
            goal = dg.get("goal") or {}
            n_opp = int(dg.get("opportunity_count") or 0)
            stats = goal.get("stats") or {}
            label = str(goal.get("goal") or "mandat")[:80]
            u_scale = 0.45 if pack_work else 1.0
            score_scale = 0.55 if pack_work else 1.0
            if n_opp > 0:
                # P↑ avec volume inbox ; U = revue opportunités ; C = spam
                p_inbox = min(0.95, 0.5 + 0.05 * min(n_opp, 8))
                detail = expected_utility(
                    p=p_inbox,
                    utility=(30.0 + 10.0 * min(n_opp, 5)) * u_scale,
                    cost=12.0 + (8.0 if pack_work else 0.0),
                )
                moves.append(
                    attach_eu(
                        {
                            "kind": "day_goal_inbox",
                            "id": goal.get("id") or "day_goal",
                            "title": f"Inbox mandat : {n_opp} opportunité(s)",
                            "score": round(0.72 * score_scale, 4),
                            "ref": goal.get("id"),
                            "payload": {"count": n_opp, "goal": label},
                            "action": "notify_day_goal_inbox",
                            "goal": f"Revue inbox mandat : {label}",
                        },
                        detail,
                    )
                )
            # Relancer seed si peu de hits récents / exploration inactive
            from exploration import engine as exploration_engine

            active_expl = bool(exploration_engine.is_active())
            queries = int(stats.get("queries") or 0)
            if not active_expl or queries < 3:
                detail = expected_utility(
                    p=0.7 if not active_expl else 0.55,
                    utility=55.0 * u_scale,
                    cost=8.0 + (10.0 if pack_work else 0.0),
                )
                moves.append(
                    attach_eu(
                        {
                            "kind": "day_goal_seed",
                            "id": f"seed:{goal.get('id')}",
                            "title": f"Poursuivre recherche mandat « {label} »",
                            "score": round(
                                (0.78 if not active_expl else 0.55) * score_scale, 4
                            ),
                            "ref": goal.get("id"),
                            "payload": {"active_expl": active_expl, "queries": queries},
                            "action": "day_goal_seed_tick",
                            "goal": label,
                        },
                        detail,
                    )
                )
            else:
                detail = expected_utility(
                    p=0.45,
                    utility=40.0 * u_scale,
                    cost=6.0 + (8.0 if pack_work else 0.0),
                )
                moves.append(
                    attach_eu(
                        {
                            "kind": "day_goal_seed",
                            "id": f"seed:{goal.get('id')}:tick",
                            "title": f"Tick seed mandat « {label} »",
                            "score": round(0.48 * score_scale, 4),
                            "ref": goal.get("id"),
                            "payload": list_day_opportunities(uid, limit=3),
                            "action": "day_goal_seed_tick",
                            "goal": label,
                        },
                        detail,
                    )
                )
    except Exception:
        pass

    # Priorité d'expérience (Wilson/β) puis classement E[U] / score
    return apply_planning_priority(uid, moves)


def resolve_action_type(move: dict[str, Any]) -> str | None:
    """Nom d'action ``action_stats`` pour un coup légal, si on peut le déduire."""
    explicit = move.get("action_type")
    if explicit:
        return str(explicit).strip() or None
    goal = str(move.get("goal") or "").strip()
    if goal:
        try:
            from world.plan import detect_scenario
            from world.plan_actions import action_for_goal

            action = action_for_goal(goal, detect_scenario(goal))
            if action is not None:
                return action.name
        except Exception:
            pass
    kind = str(move.get("kind") or "")
    if kind == "mail_utile":
        return "classer_mails"
    return None


def apply_planning_priority(
    user_id: str,
    moves: list[dict[str, Any]],
    *,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Multiplie score / E[U] par ``planning_priority`` quand des stats existent.

    Sans refus humains, le classement E[U] reste intact (facteur neutre).
    Avec des refus (demi-vie ``PLANNING_DECAY_DAYS``), le score de préférence
    baisse et le coup est dépriorisé — plancher 0,25 (P6b).
    """
    from world.action_stats import planning_priority

    adjusted: list[dict[str, Any]] = []
    for move in moves:
        m = dict(move)
        action_type = resolve_action_type(m)
        if not action_type:
            adjusted.append(m)
            continue
        try:
            pri = planning_priority(user_id, action_type, now=now)
        except Exception:
            adjusted.append(m)
            continue
        m["action_type"] = action_type
        m["planning_priority"] = {
            "score": pri.get("score"),
            "has_data": pri.get("has_data"),
            "model": pri.get("model"),
            "execution": pri.get("execution"),
            "preference": pri.get("preference"),
            "decay_days": pri.get("decay_days"),
        }
        if pri.get("has_data"):
            # Plancher anti-disparition : injection indirecte ne doit pas
            # faire tomber une action à ~0 de façon durable.
            factor = max(0.25, float(pri.get("score") or 0.0))
            m["priority_factor"] = factor
            m["score"] = round(float(m.get("score") or 0.0) * factor, 4)
            if m.get("eu") is not None:
                try:
                    m["eu"] = round(float(m["eu"]) * factor, 4)
                except (TypeError, ValueError):
                    pass
        adjusted.append(m)

    adjusted.sort(
        key=lambda row: (float(row.get("eu") or 0), float(row.get("score") or 0)),
        reverse=True,
    )
    return adjusted


def rank_moves(
    user_id: str | None = None,
    *,
    limit: int = 5,
) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    moves = collect_legal_moves(uid)
    top = moves[: max(1, int(limit))]
    best = top[0] if top and float(top[0].get("score") or 0) >= SCORE_THRESHOLD else None
    return {
        "ok": True,
        "user_id": uid,
        "threshold": SCORE_THRESHOLD,
        "count": len(moves),
        "top": top,
        "best": best,
    }


def format_human_decision_message(
    *,
    kind: str,
    title: str,
    goal: str | None = None,
    eu: float = 0.0,
    detail: dict[str, Any] | None = None,
    extra: str | None = None,
) -> str:
    """Texte chat lisible (pas de jargon brut)."""
    detail = detail or {}
    p = detail.get("p")
    kind_fr = {
        "codeur": "une offre Codeur",
        "mail_utile": "un mail utile",
        "plan": "un plan en attente",
        "state_op": "un changement d'état",
        "day_goal_inbox": "des opportunités du mandat",
        "day_goal_seed": "la recherche du mandat",
    }.get(kind, "une action")
    lines = [
        "Je viens de prioriser quelque chose pour toi.",
        f"Sujet : {title.strip() or kind_fr}.",
    ]
    if goal and goal.strip() and goal.strip() != title.strip():
        lines.append(f"Objectif : {goal.strip()[:160]}")
    if extra:
        lines.append(extra.strip())
    # E[U] en langage clair
    if p is not None:
        try:
            pct = int(round(float(p) * 100))
            lines.append(
                f"Je estime environ {pct} % de chances que ça vaille le coup "
                f"(espérance ≈ {float(eu):.0f})."
            )
        except (TypeError, ValueError):
            lines.append(f"Espérance estimée ≈ {float(eu):.0f}.")
    elif eu:
        lines.append(f"Espérance estimée ≈ {float(eu):.0f}.")
    if kind in {"plan", "codeur", "mail_utile", "state_op"}:
        lines.append(
            "C'est en attente de ton avis dans Suivi → Plans "
            "(ou dis « décide » pour la suite)."
        )
    elif kind == "day_goal_inbox":
        lines.append("Tu peux répondre « liste les opportunités du mandat » pour voir le détail.")
    elif kind == "day_goal_seed":
        lines.append("Je continue la recherche en arrière-plan.")
    return "\n".join(lines)


def _latest_session_id(user_id: str) -> str | None:
    try:
        from session.history import list_conversations

        listed = list_conversations(user_id, scope="base")
        rows = list(listed.get("data") or [])
        if not rows:
            listed = list_conversations(user_id, scope="project")
            rows = list(listed.get("data") or [])
        if not rows:
            return None
        row = rows[0] if isinstance(rows[0], dict) else {}
        return str(row.get("id") or row.get("session_id") or "") or None
    except Exception:
        return None


def notify_owner(
    user_id: str,
    *,
    title: str,
    body: str,
    eu: float = 0.0,
    ref: str | None = None,
    kind: str = "decide",
    goal: str | None = None,
    detail: dict[str, Any] | None = None,
    extra: str | None = None,
) -> dict[str, Any]:
    """Message autonome dans le **chat** (humain), + toast optionnel. Pas de mail."""
    del ref
    out: dict[str, Any] = {
        "ok": True,
        "chat": None,
        "briefing": None,
        "desktop": None,
        "eu": eu,
    }
    if not DECIDE_AUTO_MESSAGE:
        out["skipped"] = True
        out["reason"] = "auto_message_off"
        return out

    text = format_human_decision_message(
        kind=kind,
        title=title,
        goal=goal,
        eu=eu,
        detail=detail,
        extra=body if body and body.strip() not in {title, goal or ""} else extra,
    )

    # 1) Tour assistant dans la dernière conversation
    sid = _latest_session_id(user_id)
    if sid:
        try:
            from session.history import append_turn

            append_turn(
                sid,
                "assistant",
                text,
                intent="DECIDE_NEXT",
                user_id=user_id,
            )
            out["chat"] = {"ok": True, "session_id": sid}
        except Exception as exc:
            out["chat"] = {"ok": False, "error": str(exc)[:160]}
    else:
        out["chat"] = {"ok": False, "reason": "no_session"}

    # 2) Pending briefing (prochain chitchat / poll) — force pour ne pas dédupliquer
    try:
        from world.briefing import announce

        out["briefing"] = announce(
            user_id,
            text,
            kind="decide",
            title="S.I.N.D.I.A. — décision",
            force=True,
        )
    except Exception as exc:
        out["briefing"] = {"ok": False, "error": str(exc)[:160]}

    if DECIDE_CHAT_TOAST:
        try:
            from tools.notify import desktop_notify

            out["desktop"] = desktop_notify(
                user_id,
                title="S.I.N.D.I.A.",
                body=(title or text)[:180],
            )
        except Exception as exc:
            out["desktop"] = {"ok": False, "error": str(exc)[:160]}

    out["text"] = text
    return out

def propose_top_action(
    user_id: str | None = None,
    *,
    create_plan: bool = True,
) -> dict[str, Any]:
    """Choisit le top-1 et ouvre un plan HITL (pas d'effet auto)."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    ranked = rank_moves(uid, limit=5)
    best = ranked.get("best")
    if not best:
        return {
            "ok": True,
            "chosen": None,
            "reason": "aucun coup au-dessus du seuil",
            "ranked": ranked,
        }

    plan_out: dict[str, Any] | None = None
    if create_plan and best.get("action") == "ensure_world_plan" and best.get("goal"):
        try:
            from tools.notify import ensure_world_plan

            plan_out = ensure_world_plan(uid, goal=str(best["goal"]))
        except Exception as exc:
            plan_out = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "chosen": best,
        "plan": plan_out,
        "ranked": ranked,
        "summary": (
            f"Priorité du jour : [{best.get('kind')}] {best.get('title')} "
            f"(score {best.get('score')})"
        ),
    }


# --- DecideNext : observer → 1 intention → AUTO_SAFE ou HITL -----------------

import json
import threading
import time
from pathlib import Path

DECIDE_ACTIVE = os.getenv("DECIDE_ACTIVE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
DECIDE_SCHEDULER = os.getenv("DECIDE_SCHEDULER", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
DECIDE_INTERVAL_S = max(60, int(os.getenv("DECIDE_INTERVAL_S", "900") or "900"))
DECIDE_COOLDOWN_S = max(30, int(os.getenv("DECIDE_COOLDOWN_S", "600") or "600"))

_BACKEND = Path(__file__).resolve().parent.parent
_DATA = Path(os.getenv("SINDIA_DATA_DIR") or (_BACKEND / "data"))
_STATE_PATH = _DATA / "decide_next.json"
_sched_stop = threading.Event()
_sched_thread: threading.Thread | None = None


def _load_state() -> dict[str, Any]:
    _DATA.mkdir(parents=True, exist_ok=True)
    if _STATE_PATH.exists():
        try:
            raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
    return {"users": {}}


def _save_state(st: dict[str, Any]) -> None:
    try:
        _DATA.mkdir(parents=True, exist_ok=True)
        _STATE_PATH.write_text(
            json.dumps(st, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def observe(user_id: str | None = None) -> dict[str, Any]:
    """Snapshot lecture seule pour DecideNext."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    obs: dict[str, Any] = {"user_id": uid, "at": datetime.now(timezone.utc).isoformat()}
    # DigitalState compact + pack quotidien
    snap = digital_snapshot(uid)
    obs["digital"] = {
        "mail.utile_pending": snap.get("mail.utile_pending"),
        "agenda.events_today": snap.get("agenda.events_today"),
        "sindia.daily_objectives_open": snap.get("sindia.daily_objectives_open"),
        "codeur_actionable": snap.get("codeur_actionable"),
    }
    if snap.get("error"):
        obs["digital_error"] = snap["error"]
    try:
        from world.daily_objectives import pack_goals_for, status as daily_status

        ds = daily_status(uid)
        obs["daily_pack"] = {
            "ensured": bool(ds.get("ensured")),
            "ensured_day": ds.get("ensured_day"),
            "day": ds.get("day"),
            "open": ds.get("open") or 0,
            "goals": list(ds.get("goals") or pack_goals_for() or [])[:8],
            "self_improve": ds.get("self_improve"),
        }
    except Exception as exc:
        obs["daily_pack_error"] = str(exc)[:120]
    try:
        from world.day_goal import day_goal_status

        dg = day_goal_status(uid)
        obs["day_goal"] = {
            "active": bool(dg.get("active")),
            "opportunity_count": dg.get("opportunity_count") or 0,
            "goal": (dg.get("goal") or {}).get("goal") if dg.get("goal") else None,
        }
    except Exception as exc:
        obs["day_goal_error"] = str(exc)[:120]
    try:
        from exploration import engine as exploration_engine

        st = exploration_engine.status()
        obs["exploration"] = {
            "active": st.get("active"),
            "sujets": (st.get("sujets") or [])[:5],
            "web_pending": (st.get("web") or {}).get("pending"),
        }
    except Exception:
        pass
    try:
        ranked = rank_moves(uid, limit=5)
        obs["moves_count"] = ranked.get("count")
        obs["best_preview"] = (
            {
                "kind": (ranked.get("best") or {}).get("kind"),
                "title": (ranked.get("best") or {}).get("title"),
                "score": (ranked.get("best") or {}).get("score"),
                "eu": (ranked.get("best") or {}).get("eu"),
                "pack": (ranked.get("best") or {}).get("pack"),
            }
            if ranked.get("best")
            else None
        )
    except Exception:
        pass
    return obs


def _execute_move(uid: str, move: dict[str, Any]) -> dict[str, Any]:
    """Exécute actions safe / HITL ; notifie le propriétaire selon E[U]."""
    action = str(move.get("action") or "")
    kind = str(move.get("kind") or "")
    eu = float(move.get("eu") or 0.0)
    detail = move.get("eu_detail") or {}

    if action == "ensure_world_plan" and move.get("goal"):
        from tools.notify import ensure_world_plan

        plan = ensure_world_plan(uid, goal=str(move["goal"]))
        # Mode agent borné : auto-accept si scope + actions allowlist
        try:
            from world.agent_mode import try_auto_execute_plan

            auto = try_auto_execute_plan(uid, plan, move)
        except Exception as exc:
            auto = {"ok": False, "error": str(exc)[:160]}
        if auto.get("auto_accepted"):
            return {
                "mode": "agent_plan",
                "result": plan,
                "agent": auto,
                "owner_message": None,
            }
        msg = notify_owner(
            uid,
            title=str(move.get("title") or "Plan proposé"),
            body="",
            eu=eu,
            kind=kind,
            goal=str(move.get("goal") or ""),
            detail=detail if isinstance(detail, dict) else None,
            extra="J'ai ouvert un plan pour que tu puisses accepter ou refuser.",
        )
        return {
            "mode": "hitl_plan",
            "result": plan,
            "agent": auto,
            "owner_message": msg,
        }

    if action == "day_goal_seed_tick":
        from world.day_goal import bind_exploration, get_day_goal
        from exploration.search_seed import maybe_step

        cur = get_day_goal(uid)
        bound = None
        if cur.get("active"):
            bound = bind_exploration(uid, cur.get("goal"))
        seed = maybe_step(uid)
        retained = int((seed or {}).get("retained") or 0)
        hits = int((seed or {}).get("hits") or 0)
        owner = None
        if retained > 0 or eu >= 40:
            owner = notify_owner(
                uid,
                title=str(move.get("title") or "Recherche mandat"),
                body="",
                eu=max(eu, 20.0 * retained),
                kind="day_goal_seed",
                goal=str(move.get("goal") or ""),
                detail=detail if isinstance(detail, dict) else None,
                extra=(
                    f"J'ai trouvé {retained} lien(s) utile(s) "
                    f"sur {hits} résultat(s) de recherche."
                    if retained
                    else "Un tour de recherche vient de tourner."
                ),
            )
        return {
            "mode": "auto_safe",
            "bound": bound,
            "seed": seed,
            "owner_message": owner,
        }

    if action == "notify_day_goal_inbox":
        from world.day_goal import list_day_opportunities

        inbox = list_day_opportunities(uid, limit=5)
        n = int(inbox.get("count") or 0)
        titles = [
            str((r or {}).get("title") or "")[:60]
            for r in (inbox.get("data") or [])[:3]
            if isinstance(r, dict)
        ]
        apercu = " ; ".join(t for t in titles if t) or "voir l'inbox"
        msg = notify_owner(
            uid,
            title=f"{n} opportunité(s) dans le mandat",
            body="",
            eu=eu,
            kind="day_goal_inbox",
            goal=str(move.get("goal") or ""),
            detail=detail if isinstance(detail, dict) else None,
            extra=f"Aperçu : {apercu}.",
        )
        return {"mode": "auto_safe", "owner_message": msg, "inbox": inbox}

    if action in {"review_plan", "review_state_op"}:
        msg = notify_owner(
            uid,
            title=str(move.get("title") or "À trancher"),
            body="",
            eu=eu,
            kind=kind if kind in {"plan", "state_op"} else "plan",
            goal=str(move.get("goal") or ""),
            detail=detail if isinstance(detail, dict) else None,
            extra="Il y a quelque chose en attente de ton feu vert.",
        )
        return {"mode": "notify_hitl", "owner_message": msg}

    return {"mode": "noop", "reason": f"action inconnue: {action}"}


def decide_next(
    user_id: str | None = None,
    *,
    execute: bool = True,
    force: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Boucle autonomie : observe → top-1 → exécute (safe) ou notifie HITL."""
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not DECIDE_ACTIVE and not force:
        return {
            "ok": True,
            "skipped": True,
            "reason": "decide_inactive",
            "reply": "DecideNext désactivé (DECIDE_ACTIVE=0).",
        }

    st = _load_state()
    bucket = (st.get("users") or {}).get(uid) or {}
    last_at = bucket.get("last_at")
    last_kind = bucket.get("last_kind")
    if not force and last_at:
        try:
            prev = datetime.fromisoformat(str(last_at).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - prev).total_seconds()
            if age < DECIDE_COOLDOWN_S:
                return {
                    "ok": True,
                    "skipped": True,
                    "reason": "cooldown",
                    "cooldown_s": DECIDE_COOLDOWN_S,
                    "age_s": int(age),
                    "last_kind": last_kind,
                    "reply": (
                        f"DecideNext en cooldown ({int(DECIDE_COOLDOWN_S - age)}s) "
                        f"— dernier coup : {last_kind or '?'}."
                    ),
                    "observe": observe(uid),
                }
        except Exception:
            pass

    # Seed pack du jour (idempotent) avant observe / classement
    pack_ensure = ensure_daily_pack(uid)

    obs = observe(uid)
    ranked = rank_moves(uid, limit=5)
    best = ranked.get("best")
    if not best:
        reply = "Rien à prioriser pour l'instant (aucun coup au-dessus du seuil)."
        bucket.update(
            {
                "last_at": datetime.now(timezone.utc).isoformat(),
                "last_kind": "idle",
                "last_summary": reply,
            }
        )
        st.setdefault("users", {})[uid] = bucket
        _save_state(st)
        return {
            "ok": True,
            "chosen": None,
            "executed": None,
            "observe": obs,
            "ranked": ranked,
            "pack_ensure": pack_ensure,
            "reply": reply,
        }

    executed = None
    if execute:
        try:
            executed = _execute_move(uid, best)
        except Exception as exc:
            executed = {"mode": "error", "error": str(exc)[:200]}

    eu = float(best.get("eu") or 0.0)
    detail = best.get("eu_detail") or {}
    summary = (
        f"Décision : [{best.get('kind')}] {best.get('title')} "
        f"(E[U]={eu:.1f}, P={detail.get('p', '?')}, "
        f"score {best.get('score')}, "
        f"mode {(executed or {}).get('mode') or 'rank'})."
    )
    bucket.update(
        {
            "last_at": datetime.now(timezone.utc).isoformat(),
            "last_kind": best.get("kind"),
            "last_action": best.get("action"),
            "last_summary": summary,
            "last_score": best.get("score"),
            "last_eu": eu,
            "last_eu_detail": detail,
        }
    )
    hist = list(bucket.get("history") or [])
    hist.append(
        {
            "at": bucket["last_at"],
            "kind": best.get("kind"),
            "action": best.get("action"),
            "title": best.get("title"),
            "mode": (executed or {}).get("mode"),
            "eu": eu,
            "p": detail.get("p"),
        }
    )
    bucket["history"] = hist[-30:]
    st.setdefault("users", {})[uid] = bucket
    _save_state(st)

    return {
        "ok": True,
        "chosen": best,
        "executed": executed,
        "observe": obs,
        "ranked": ranked,
        "pack_ensure": pack_ensure,
        "reply": summary,
        "summary": summary,
        "eu": eu,
        "eu_detail": detail,
        "owner_message": (executed or {}).get("owner_message"),
    }


def decide_status(user_id: str | None = None, **_extra) -> dict[str, Any]:
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _load_state()
    bucket = (st.get("users") or {}).get(uid) or {}
    return {
        "ok": True,
        "active": DECIDE_ACTIVE,
        "scheduler": DECIDE_SCHEDULER,
        "interval_s": DECIDE_INTERVAL_S,
        "cooldown_s": DECIDE_COOLDOWN_S,
        "last": {
            "at": bucket.get("last_at"),
            "kind": bucket.get("last_kind"),
            "action": bucket.get("last_action"),
            "summary": bucket.get("last_summary"),
            "score": bucket.get("last_score"),
        },
        "history": list(bucket.get("history") or [])[-8:],
        "observe": observe(uid),
        "reply": bucket.get("last_summary")
        or "Aucune décision encore — dis « décide » ou attends le scheduler.",
    }


def _scheduler_loop() -> None:
    uid = DEFAULT_USER
    print(
        f"[decide] scheduler on interval={DECIDE_INTERVAL_S}s "
        f"cooldown={DECIDE_COOLDOWN_S}s user={uid}"
    )
    while not _sched_stop.is_set():
        try:
            if DECIDE_ACTIVE:
                decide_next(uid, execute=True, force=False)
        except Exception as exc:
            print(f"[decide] tick failed: {exc}")
        _sched_stop.wait(DECIDE_INTERVAL_S)


def start_scheduler() -> bool:
    global _sched_thread
    if not DECIDE_SCHEDULER or not DECIDE_ACTIVE:
        return False
    if _sched_thread and _sched_thread.is_alive():
        return True
    _sched_stop.clear()
    _sched_thread = threading.Thread(
        target=_scheduler_loop, name="sindia-decide-scheduler", daemon=True
    )
    _sched_thread.start()
    return True


def stop_scheduler() -> None:
    _sched_stop.set()
