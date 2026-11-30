"""P2 — Actions = opérateurs d'état HITL sur DigitalState (s_t).

Un opérateur est une transformation pure (set / delta / clamp) sur un ou
plusieurs slots. Rien n'est appliqué au monde réel sans acceptation humaine
(file `pending` → accept/reject). Kill switch : WORLD_OPS_ACTIVE.
"""

from __future__ import annotations

import json
import os
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from core.identity import DEFAULT_USER_ID
from world.digital_state import SLOT_ORDER, _empty_slot, _fill_slot, build_digital_state

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

WORLD_OPS_ACTIVE = os.getenv("WORLD_OPS_ACTIVE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)

# File HITL en mémoire de processus (MVP). Persistance DB = dette P2+.
_pending: dict[str, dict[str, Any]] = {}
_history: list[dict[str, Any]] = []


def ops_enabled() -> bool:
    return WORLD_OPS_ACTIVE


def _now_iso(now: datetime | None = None) -> str:
    t = now or datetime.now(timezone.utc)
    return t.isoformat() if hasattr(t, "isoformat") else str(t)


def make_op(
    *,
    kind: str,
    slot_id: str,
    value: float | None = None,
    delta: float | None = None,
    reason: str = "",
    requires_hitl: bool = True,
    source: str = "ops:manual",
    meta: dict | None = None,
) -> dict[str, Any]:
    """Construit un descripteur d'opérateur (déterministe, sans side-effect)."""
    kind_n = (kind or "set").strip().lower()
    if kind_n not in {"set", "delta", "clamp_max", "clamp_min", "flag_anomalie"}:
        raise ValueError(f"kind opérateur inconnu: {kind}")
    if slot_id not in SLOT_ORDER and not slot_id.startswith(("web.", "doc.", "pred.")):
        # slots hors catalogue : autorisés si préfixe connu (P5+) ou exact
        if slot_id not in SLOT_ORDER:
            pass  # apply vérifiera présence dans l'état cible
    op = {
        "op_id": str(uuid.uuid4()),
        "kind": kind_n,
        "slot_id": slot_id,
        "value": None if value is None else float(value),
        "delta": None if delta is None else float(delta),
        "reason": (reason or "").strip(),
        "requires_hitl": bool(requires_hitl),
        "source": source,
        "meta": meta or {},
        "created_at": _now_iso(),
    }
    return op


def apply_op(
    state: dict[str, Any],
    op: dict[str, Any],
    *,
    inplace: bool = False,
) -> dict[str, Any]:
    """Applique un opérateur sur une copie de s_t (pur si inplace=False)."""
    st = state if inplace else deepcopy(state)
    slots = st.setdefault("slots", {})
    sid = str(op.get("slot_id") or "")
    if not sid:
        raise ValueError("slot_id requis")
    slot = slots.get(sid) or _empty_slot(sid)
    kind = str(op.get("kind") or "set")
    cur = slot.get("value")
    new_val = cur
    anomalie = bool(slot.get("anomalie"))

    if kind == "set":
        new_val = op.get("value")
    elif kind == "delta":
        base = 0.0 if cur is None else float(cur)
        new_val = base + float(op.get("delta") or 0.0)
    elif kind == "clamp_max":
        lim = float(op.get("value"))
        if cur is not None:
            new_val = min(float(cur), lim)
    elif kind == "clamp_min":
        lim = float(op.get("value"))
        if cur is not None:
            new_val = max(float(cur), lim)
    elif kind == "flag_anomalie":
        anomalie = bool(op.get("value") if op.get("value") is not None else True)
        new_val = cur
    else:
        raise ValueError(f"kind inconnu: {kind}")

    slots[sid] = _fill_slot(
        slot,
        value=new_val,
        source=str(op.get("source") or "ops:apply"),
        anomalie=anomalie,
        observed_at=_now_iso(),
        confidence=1.0,
    )
    # summary recalculé
    n_obs = sum(1 for s in slots.values() if s.get("confidence", 0) > 0)
    n_ano = sum(1 for s in slots.values() if s.get("anomalie"))
    st["summary"] = {
        "n_slots": len(st.get("slot_order") or slots),
        "n_observed": n_obs,
        "n_anomalies": n_ano,
    }
    st["read_only"] = False
    return st


def apply_ops(
    state: dict[str, Any],
    ops: list[dict[str, Any]],
) -> dict[str, Any]:
    st = deepcopy(state)
    for op in ops:
        apply_op(st, op, inplace=True)
    return st


def propose_op(
    user_id: str | None = None,
    *,
    kind: str = "set",
    slot_id: str,
    value: float | None = None,
    delta: float | None = None,
    reason: str = "",
    source: str = "ops:propose",
    preview_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Propose un opérateur HITL (pending). Aucun effet hors file."""
    if not ops_enabled():
        return {"ok": False, "error": "WORLD_OPS_ACTIVE off"}
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    try:
        op = make_op(
            kind=kind,
            slot_id=slot_id,
            value=value,
            delta=delta,
            reason=reason,
            requires_hitl=True,
            source=source,
        )
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    base = preview_state or build_digital_state(uid)
    try:
        preview = apply_op(base, op)
    except Exception as exc:
        return {"ok": False, "error": f"preview impossible: {exc}"}

    entry = {
        "ok": True,
        "statut": "pending",
        "user_id": uid,
        "op": op,
        "preview_summary": preview.get("summary"),
        "preview_slot": (preview.get("slots") or {}).get(slot_id),
    }
    _pending[op["op_id"]] = entry
    return entry


def list_pending_ops(user_id: str | None = None) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    rows = [
        e for e in _pending.values()
        if e.get("user_id") == uid and e.get("statut") == "pending"
    ]
    rows.sort(key=lambda e: e.get("op", {}).get("created_at") or "")
    return {"ok": True, "user_id": uid, "data": rows, "count": len(rows)}


def decide_op(
    user_id: str | None,
    op_id: str,
    *,
    accept: bool,
    apply_to_cache: bool = True,
) -> dict[str, Any]:
    """HITL : accept → applique sur cache continuous ; reject → archive."""
    if not ops_enabled():
        return {"ok": False, "error": "WORLD_OPS_ACTIVE off"}
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    entry = _pending.get(op_id)
    if not entry or entry.get("user_id") != uid:
        return {"ok": False, "error": "opérateur introuvable"}
    if entry.get("statut") != "pending":
        return {"ok": False, "error": f"déjà tranché ({entry.get('statut')})"}

    if not accept:
        entry["statut"] = "rejected"
        entry["decided_at"] = _now_iso()
        _history.append(dict(entry))
        _pending.pop(op_id, None)
        return {"ok": True, "statut": "rejected", "op": entry.get("op")}

    # accept
    from world.continuous import get_cached_state, refresh_user

    base = get_cached_state(uid) or build_digital_state(uid)
    new_state = apply_op(base, entry["op"])
    if apply_to_cache:
        # Réinjecte dans le cache continuous sans rebuild capteurs
        try:
            import world.continuous as cont

            cont._cache[uid] = new_state
        except Exception:
            refresh_user(uid, persist=False)

    entry["statut"] = "accepted"
    entry["decided_at"] = _now_iso()
    entry["applied_slot"] = (new_state.get("slots") or {}).get(
        entry["op"]["slot_id"]
    )
    _history.append(dict(entry))
    _pending.pop(op_id, None)
    return {
        "ok": True,
        "statut": "accepted",
        "op": entry.get("op"),
        "state": new_state,
    }


def clear_ops_store() -> None:
    """Tests uniquement."""
    _pending.clear()
    _history.clear()


def ops_from_plan_steps(steps: list[dict] | None) -> list[dict[str, Any]]:
    """Extrait des opérateurs depuis les steps d'un world_plan (best-effort)."""
    out: list[dict[str, Any]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        op_spec = step.get("op") or step.get("state_op")
        if isinstance(op_spec, dict) and op_spec.get("slot_id"):
            try:
                out.append(
                    make_op(
                        kind=str(op_spec.get("kind") or "set"),
                        slot_id=str(op_spec["slot_id"]),
                        value=op_spec.get("value"),
                        delta=op_spec.get("delta"),
                        reason=str(step.get("label") or step.get("title") or ""),
                        source="plan:step",
                        meta={"step": step.get("id") or step.get("n")},
                    )
                )
            except ValueError:
                continue
            continue
        label = str(step.get("label") or step.get("title") or step.get("action") or "")
        low = label.casefold()
        if "cpu" in low and any(
            k in low for k in ("sous", "rédui", "redui", "baisser")
        ):
            out.append(
                make_op(
                    kind="clamp_max",
                    slot_id="machine.cpu_pct",
                    value=70.0,
                    reason=label[:120],
                    source="plan:heuristic",
                )
            )
        elif "mail" in low and any(
            k in low for k in ("trait", "vidé", "vide", "inbox", "utile")
        ):
            out.append(
                make_op(
                    kind="set",
                    slot_id="mail.utile_pending",
                    value=0.0,
                    reason=label[:120],
                    source="plan:heuristic",
                )
            )
    return out


def propose_ops_for_plan(
    user_id: str | None,
    plan: dict[str, Any],
) -> dict[str, Any]:
    """À partir d'un plan HITL, propose des opérateurs d'état liés."""
    if not ops_enabled():
        return {"ok": False, "error": "WORLD_OPS_ACTIVE off", "proposed": []}
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    steps = plan.get("steps") or []
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except Exception:
            steps = []
    ops = ops_from_plan_steps(steps)
    proposed = []
    for op in ops:
        entry = propose_op(
            uid,
            kind=op["kind"],
            slot_id=op["slot_id"],
            value=op.get("value"),
            delta=op.get("delta"),
            reason=op.get("reason") or "",
            source=op.get("source") or "plan:step",
        )
        if entry.get("ok"):
            proposed.append(entry)
    return {
        "ok": True,
        "user_id": uid,
        "plan_id": plan.get("id"),
        "proposed": proposed,
        "count": len(proposed),
    }
