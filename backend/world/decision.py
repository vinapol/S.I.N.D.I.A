"""Couche décision pragmatique — heuristique E[U] sur coups déjà légaux.

Le graphe / pipelines filtrent l'espace des coups. Ici on **classe** et on
propose le top-1 (HITL) — jamais d'envoi mail ni d'effet destructif auto.

Réf. docs/later-decision-layer.md
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from core.identity import DEFAULT_USER_ID

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)
TJM = float(os.getenv("MOISE_TJM") or os.getenv("SLACK_CODEUR_TJM") or "200")
# Score minimal pour proposer un coup (sinon « rien à prioriser »)
SCORE_THRESHOLD = float(os.getenv("DECISION_SCORE_THRESHOLD") or "0.35")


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


def _score_codeur_row(row: dict[str, Any]) -> float:
    """Utilité attendue proxy : statut + TJM implicite + fraîcheur."""
    status = str(row.get("status") or "").casefold()
    base = {
        "ready": 0.85,
        "soft": 0.55,
        "error": 0.15,
        "closed": 0.0,
    }.get(status, 0.4)
    fresh = _parse_ts(row.get("updated_at") or row.get("created_at"))
    # Budget / jours si présents
    days = float(row.get("days") or row.get("jh") or 0) or 0.0
    budget = float(row.get("budget") or 0) or (days * TJM if days else TJM)
    money = min(1.0, budget / max(TJM * 5, 1.0))  # normalisé ~5j
    title = str(row.get("title") or "").casefold()
    it_bonus = 0.1 if any(
        k in title for k in ("react", "api", "python", "fullstack", "mobile", "next")
    ) else 0.0
    return round(0.45 * base + 0.30 * fresh + 0.20 * money + it_bonus, 4)


def _score_mail_utile(item: dict[str, Any]) -> float:
    fresh = _parse_ts(item.get("date") or item.get("internalDate"))
    subj = str(item.get("subject") or item.get("title") or "").casefold()
    from_ = str(item.get("from") or "").casefold()
    biz = 0.15 if any(
        k in subj or k in from_
        for k in ("devis", "facture", "mission", "projet", "rdv", "contrat")
    ) else 0.0
    return round(0.55 * fresh + 0.30 + biz, 4)


def _score_plan(plan: dict[str, Any]) -> float:
    fresh = _parse_ts(plan.get("created_at") or plan.get("updated_at"))
    goal = str(plan.get("goal") or "").casefold()
    prio = 0.2 if any(
        k in goal for k in ("codeur", "mail", "prospect", "facture", "lead")
    ) else 0.0
    return round(0.5 * fresh + 0.35 + prio, 4)


def collect_legal_moves(user_id: str | None = None) -> list[dict[str, Any]]:
    """Coups déjà filtrés par les pipelines (légaux) — pas de LLM."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    moves: list[dict[str, Any]] = []

    # 1) Suivi Codeur ouvert
    try:
        from world.slack_codeur import list_codeur_suivi

        out = list_codeur_suivi(include_closed=False) or {}
        rows = out.get("data") if isinstance(out, dict) else out
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            st = str(row.get("statut") or row.get("status") or "").casefold()
            if st in {"closed", "done"}:
                continue
            # Normaliser pour le scoreur
            scored_row = {
                **row,
                "status": row.get("status") or row.get("statut") or "soft",
            }
            score = _score_codeur_row(scored_row)
            moves.append(
                {
                    "kind": "codeur",
                    "id": row.get("id") or row.get("codeur_url") or row.get("title"),
                    "title": row.get("title") or "Offre Codeur",
                    "score": score,
                    "eu": score * TJM,  # proxy E[U] en € TJM-jour
                    "ref": row.get("codeur_url") or row.get("texer_url"),
                    "payload": row,
                    "action": "ensure_world_plan",
                    "goal": f"Traiter offre Codeur : {(row.get('title') or '')[:80]}",
                }
            )
    except Exception:
        pass

    # 2) Plans HITL pending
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
                score = _score_plan(row)
                moves.append(
                    {
                        "kind": "plan",
                        "id": row.get("id"),
                        "title": row.get("goal") or "Plan HITL",
                        "score": score,
                        "eu": score * 50.0,
                        "ref": row.get("id"),
                        "payload": row,
                        "action": "review_plan",
                        "goal": row.get("goal"),
                    }
                )
        finally:
            conn.close()
    except Exception:
        pass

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
            score = _score_mail_utile(item)
            moves.append(
                {
                    "kind": "mail_utile",
                    "id": item.get("id") or item.get("thread_id"),
                    "title": item.get("subject") or item.get("title") or "Mail utile",
                    "score": score,
                    "eu": score * 40.0,
                    "ref": item.get("id"),
                    "payload": item,
                    "action": "ensure_world_plan",
                    "goal": f"Traiter mail utile : {(item.get('subject') or item.get('title') or '')[:80]}",
                }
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
                score = 0.5
                moves.append(
                    {
                        "kind": "state_op",
                        "id": op.get("op_id"),
                        "title": (
                            f"Op {op.get('kind')} → {sid}"
                            + (f" ({op.get('reason')})" if op.get("reason") else "")
                        )[:120],
                        "score": score,
                        "eu": score * 30.0,
                        "ref": op.get("op_id"),
                        "payload": entry,
                        "action": "review_state_op",
                        "goal": op.get("reason") or sid,
                    }
                )
    except Exception:
        pass

    moves.sort(key=lambda m: float(m.get("score") or 0), reverse=True)
    return moves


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
