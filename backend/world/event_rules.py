"""P3 — Dynamique événementielle sur s_t (triggers déterministes).

Règles déclaratives : condition sur slot(s) → événement journal / proposition
d'opérateur HITL. Pas de LLM. Kill switch : WORLD_EVENT_RULES_ACTIVE.
"""

from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Callable

from core.identity import DEFAULT_USER_ID

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

WORLD_EVENT_RULES_ACTIVE = os.getenv(
    "WORLD_EVENT_RULES_ACTIVE", "1"
).strip().lower() not in ("", "0", "false", "no", "off")

# Anti-spam processus : dernière déclenchement par (user, rule_id)
_last_fire: dict[str, float] = {}


def event_rules_enabled() -> bool:
    return WORLD_EVENT_RULES_ACTIVE


def _slot_val(state: dict[str, Any], slot_id: str) -> float | None:
    slot = (state.get("slots") or {}).get(slot_id) or {}
    v = slot.get("value")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _cmp(op: str, left: float | None, right: float) -> bool:
    if left is None:
        return False
    if op == ">":
        return left > right
    if op == ">=":
        return left >= right
    if op == "<":
        return left < right
    if op == "<=":
        return left <= right
    if op in {"==", "="}:
        return left == right
    if op == "!=":
        return left != right
    return False


# Catalogue MVP — mail / réseau / machine (extensible)
# notify=True → toast bureau ; plan_goal → world_plan HITL (dédup)
DEFAULT_RULES: list[dict[str, Any]] = [
    {
        "id": "mail_utile_alert",
        "slot_id": "mail.utile_pending",
        "op": ">",
        "seuil": 0.0,
        "action": "event",
        "label": "Mail utile en attente",
        "anti_spam_s": 600,
        "notify": True,
        "plan_goal": "Traiter les mails utiles en attente (triage HITL)",
        "propose_op": {
            "kind": "set",
            "slot_id": "mail.utile_pending",
            "value": 0.0,
            "reason": "Traiter mails utiles (trigger event_rules)",
        },
    },
    {
        "id": "network_down",
        "slot_id": "network.reachable",
        "op": "==",
        "seuil": 0.0,
        "action": "event",
        "label": "Réseau injoignable",
        "anti_spam_s": 300,
        "notify": True,
        "plan_goal": "Vérifier la connectivité réseau",
    },
    {
        "id": "network_latency_high",
        "slot_id": "network.latence_ms",
        "op": ">",
        "seuil": 200.0,
        "action": "event",
        "label": "Latence réseau élevée",
        "anti_spam_s": 600,
        "notify": True,
    },
    {
        "id": "cpu_hot",
        "slot_id": "machine.cpu_pct",
        "op": ">",
        "seuil": 90.0,
        "action": "event",
        "label": "CPU élevé (slot)",
        "anti_spam_s": 300,
        "notify": True,
        "plan_goal": "Réduire la charge CPU (processus lourds)",
        "propose_op": {
            "kind": "clamp_max",
            "slot_id": "machine.cpu_pct",
            "value": 70.0,
            "reason": "Réduire charge CPU (trigger event_rules)",
        },
    },
]


def match_rule(state: dict[str, Any], rule: dict[str, Any]) -> bool:
    return _cmp(
        str(rule.get("op") or ">"),
        _slot_val(state, str(rule.get("slot_id") or "")),
        float(rule.get("seuil") or 0.0),
    )


def _spam_key(user_id: str, rule_id: str) -> str:
    return f"{user_id}::{rule_id}"


def _allowed(user_id: str, rule: dict[str, Any], now_ts: float) -> bool:
    key = _spam_key(user_id, str(rule.get("id")))
    last = _last_fire.get(key)
    if last is None:
        return True
    return (now_ts - last) >= float(rule.get("anti_spam_s") or 0)


def evaluate_state(
    state: dict[str, Any],
    *,
    user_id: str | None = None,
    rules: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    propose_ops: bool = True,
    emit_events: bool = True,
    emit_notify: bool = True,
    create_plans: bool = True,
    event_writer: Callable[..., dict] | None = None,
) -> dict[str, Any]:
    """Évalue les règles sur s_t. Side-effects optionnels (events / toast / plans / ops)."""
    if not event_rules_enabled():
        return {"ok": True, "skipped": True, "fired": []}

    uid = (user_id or state.get("user_id") or DEFAULT_USER).strip() or DEFAULT_USER
    t = now or datetime.now(timezone.utc)
    now_ts = t.timestamp()
    catalog = rules if rules is not None else DEFAULT_RULES
    fired: list[dict[str, Any]] = []
    proposed: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    notifies: list[dict[str, Any]] = []
    plans: list[dict[str, Any]] = []

    for rule in catalog:
        if not match_rule(state, rule):
            continue
        if not _allowed(uid, rule, now_ts):
            fired.append(
                {
                    "rule_id": rule.get("id"),
                    "skipped": "anti_spam",
                    "slot_id": rule.get("slot_id"),
                }
            )
            continue

        _last_fire[_spam_key(uid, str(rule.get("id")))] = now_ts
        item: dict[str, Any] = {
            "rule_id": rule.get("id"),
            "slot_id": rule.get("slot_id"),
            "label": rule.get("label"),
            "value": _slot_val(state, str(rule.get("slot_id") or "")),
        }

        if emit_events and rule.get("action") == "event":
            payload = {
                "user_id": uid,
                "contenu": f"[world] {rule.get('label')} ({rule.get('slot_id')}="
                f"{item['value']})",
                "source": "world:event_rules",
                "metrique": str(rule.get("slot_id") or "").split(".")[-1],
                "valeur": item["value"],
                "tags": ["world", "event_rules", str(rule.get("id"))],
            }
            if event_writer is not None:
                events.append(event_writer(**payload))
            else:
                try:
                    from memory.events import create_event

                    events.append(create_event(**payload))
                except Exception as exc:
                    events.append({"ok": False, "error": str(exc)})

        if emit_notify and rule.get("notify"):
            body = (
                f"{rule.get('label')} — {rule.get('slot_id')}="
                f"{item['value']}"
            )
            try:
                from tools.notify import desktop_notify

                note = desktop_notify(
                    uid,
                    title="S.I.N.D.I.A. · monde",
                    body=body,
                    manual_key=f"event_rules:{rule.get('id')}",
                )
                notifies.append(note)
                item["notified"] = bool(note.get("ok"))
            except Exception as exc:
                item["notify_error"] = str(exc)

        if create_plans and rule.get("plan_goal"):
            goal = str(rule["plan_goal"]).strip()
            if goal:
                try:
                    from tools.notify import ensure_world_plan

                    plan = ensure_world_plan(uid, goal=goal)
                    plans.append(plan)
                    item["plan_ok"] = bool(plan.get("ok"))
                    item["plan_dedup"] = bool(plan.get("deduplique"))
                except Exception as exc:
                    item["plan_error"] = str(exc)

        if propose_ops and rule.get("propose_op"):
            spec = rule["propose_op"]
            try:
                from world.ops import propose_op

                prop = propose_op(
                    uid,
                    kind=str(spec.get("kind") or "set"),
                    slot_id=str(spec["slot_id"]),
                    value=spec.get("value"),
                    delta=spec.get("delta"),
                    reason=str(spec.get("reason") or rule.get("label") or ""),
                    source="event_rules:" + str(rule.get("id")),
                    preview_state=state,
                )
                proposed.append(prop)
                item["op_proposed"] = prop.get("ok")
            except Exception as exc:
                item["op_error"] = str(exc)

        fired.append(item)

    return {
        "ok": True,
        "skipped": False,
        "user_id": uid,
        "fired": fired,
        "n_fired": sum(1 for f in fired if not f.get("skipped")),
        "proposed_ops": proposed,
        "events": events,
        "notifies": notifies,
        "plans": plans,
    }


def after_state_refresh(
    refresh_result: dict[str, Any] | None,
    *,
    get_state: Callable[[str], dict | None] | None = None,
) -> dict[str, Any]:
    """Hook : après refresh continuous, évalue les règles si slots ont changé."""
    if not event_rules_enabled():
        return {"ok": True, "skipped": True}
    if not refresh_result or refresh_result.get("skipped"):
        return {"ok": True, "skipped": True, "reason": "no refresh"}

    results = []
    for row in refresh_result.get("refreshed") or []:
        if row.get("skipped") or not row.get("ok"):
            continue
        # Ne fire que s'il y a eu un changement de slots (évite spam idle)
        if int(row.get("n_changed") or 0) <= 0:
            continue
        uid = str(row.get("user_id") or DEFAULT_USER)
        if get_state is not None:
            st = get_state(uid)
        else:
            from world.continuous import get_cached_state

            st = get_cached_state(uid)
        if not st:
            continue
        results.append(evaluate_state(st, user_id=uid))
    return {"ok": True, "skipped": False, "evaluations": results}


def clear_antispam() -> None:
    _last_fire.clear()


# Compteurs in-process : (user_id, slot_id) → occurrences de transition
_transition_support: dict[tuple[str, str], int] = {}
_TRANSITION_SUPPORT_N = int(os.getenv("SLOT_TRANSITION_SUPPORT_N", "3") or "3")


def clear_transition_support() -> None:
    _transition_support.clear()


def learn_slot_transitions(
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Journalise transitions de slots ; propose causal_candidates si support ≥ N.

    Pas d'auto-fire de règles — candidats HITL seulement.
    """
    if not before or not after:
        return {"ok": True, "transitions": [], "candidates": []}
    from world.continuous import delta_slots

    uid = (user_id or after.get("user_id") or "").strip() or "default"
    deltas = delta_slots(before, after)
    transitions = []
    for d in deltas:
        sid = d["id"]
        transitions.append(
            {
                "user_id": uid,
                "slot_id": sid,
                "from": d["from"],
                "to": d["to"],
                "source": "learn:slot_transition",
            }
        )
        key = (uid, sid)
        _transition_support[key] = _transition_support.get(key, 0) + 1

    candidates: list[dict[str, Any]] = []
    threshold = max(1, _TRANSITION_SUPPORT_N)
    for t in transitions:
        sid = t["slot_id"]
        support = _transition_support.get((uid, sid), 0)
        if support < threshold:
            continue
        cand = _propose_slot_causal_candidate(
            uid,
            slot_id=sid,
            from_v=t["from"],
            to_v=t["to"],
            support=support,
        )
        if cand.get("ok") and cand.get("id"):
            candidates.append(cand)

    return {
        "ok": True,
        "transitions": transitions,
        "n": len(transitions),
        "candidates": candidates,
        "support": {
            f"{k[0]}:{k[1]}": v
            for k, v in _transition_support.items()
            if k[0] == uid
        },
    }


def _propose_slot_causal_candidate(
    user_id: str,
    *,
    slot_id: str,
    from_v: Any,
    to_v: Any,
    support: int,
) -> dict[str, Any]:
    """Insert HITL dans causal_candidates (métrique slot → seuil observé)."""
    # Pair : slot courant vs « transition observée » (self-pair informative)
    metrique_a = str(slot_id)
    metrique_b = f"{slot_id}__next"
    try:
        seuil_a = float(from_v) if from_v is not None else 0.0
    except (TypeError, ValueError):
        seuil_a = 0.0
    try:
        seuil_b = float(to_v) if to_v is not None else 0.0
    except (TypeError, ValueError):
        seuil_b = 0.0

    try:
        from db import get_connection

        conn = get_connection()
    except Exception as exc:
        return {"ok": False, "error": str(exc), "slot_id": slot_id}

    try:
        row = conn.execute(
            """
            INSERT INTO causal_candidates (
                user_id, metrique_a, metrique_b, op, seuil_a, seuil_b,
                periodes, occurrences, occasions, taux,
                delai_moyen_s, fenetre_s, source
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'learn:slot_transition')
            ON CONFLICT (user_id, metrique_a, metrique_b, statut) DO NOTHING
            RETURNING id
            """,
            (
                user_id,
                metrique_a,
                metrique_b,
                "transition",
                seuil_a,
                seuil_b,
                1,
                support,
                support,
                1.0,
                0.0,
                300,
            ),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": True, "deduplique": True, "slot_id": slot_id}
        return {
            "ok": True,
            "id": str(row["id"]),
            "slot_id": slot_id,
            "support": support,
            "source": "learn:slot_transition",
        }
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc), "slot_id": slot_id}
    finally:
        conn.close()
