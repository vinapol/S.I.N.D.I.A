"""P6 — Boucle prédiction d'état + calibration (MVP).

Prédit les valeurs de slots à t+Δ à partir du dernier s_t + règles event/
causales simples. Compare ensuite aux observations pour calibrer une
confiance par slot. Kill switch : WORLD_PREDICT_ACTIVE (défaut OFF — opt-in).
"""

from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from core.identity import DEFAULT_USER_ID
from world.digital_state import SLOT_ORDER, build_digital_state, slot_vector

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

WORLD_PREDICT_ACTIVE = os.getenv(
    "WORLD_PREDICT_ACTIVE", "0"
).strip().lower() not in ("", "0", "false", "no", "off")

# Confiance calibrée par slot (processus) — bornée [0.05, 0.95]
_calibration: dict[str, float] = {}
_pending_preds: list[dict[str, Any]] = []


def predict_enabled() -> bool:
    return WORLD_PREDICT_ACTIVE


def get_calibration() -> dict[str, float]:
    return dict(_calibration)


def clear_predict_state() -> None:
    _calibration.clear()
    _pending_preds.clear()


def _slot_value(state: dict[str, Any], sid: str) -> float | None:
    v = ((state.get("slots") or {}).get(sid) or {}).get("value")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def predict_state(
    state: dict[str, Any] | None = None,
    *,
    user_id: str | None = None,
    horizon_s: int = 300,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Prédit s_{t+Δ} : persistence + triggers event_rules (dry)."""
    if not predict_enabled():
        return {"ok": False, "error": "WORLD_PREDICT_ACTIVE off", "skipped": True}

    uid = (user_id or (state or {}).get("user_id") or DEFAULT_USER).strip() or DEFAULT_USER
    base = state or build_digital_state(uid)
    pred = deepcopy(base)
    t = now or datetime.now(timezone.utc)
    changes: list[dict[str, Any]] = []

    # 1) Persistence naïve (valeur inchangée) + confiance calibrée
    for sid in SLOT_ORDER:
        conf = float(_calibration.get(sid, 0.55))
        slot = (pred.get("slots") or {}).get(sid)
        if not slot:
            continue
        slot = dict(slot)
        slot["confidence"] = conf
        slot["source"] = "predict:persist"
        pred["slots"][sid] = slot

    # 2) Si event_rules matcherait, projette l'effet propose_op (sans HITL)
    try:
        from world.event_rules import DEFAULT_RULES, match_rule
        from world.ops import apply_op, make_op

        for rule in DEFAULT_RULES:
            if not match_rule(base, rule):
                continue
            spec = rule.get("propose_op")
            if not spec:
                continue
            op = make_op(
                kind=str(spec.get("kind") or "set"),
                slot_id=str(spec["slot_id"]),
                value=spec.get("value"),
                delta=spec.get("delta"),
                source="predict:event_rule",
            )
            apply_op(pred, op, inplace=True)
            sid = str(spec["slot_id"])
            conf = min(0.95, float(_calibration.get(sid, 0.55)) + 0.1)
            pred["slots"][sid]["confidence"] = conf
            changes.append(
                {
                    "rule_id": rule.get("id"),
                    "slot_id": sid,
                    "predicted": pred["slots"][sid].get("value"),
                }
            )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    entry = {
        "user_id": uid,
        "t": t.isoformat(),
        "horizon_s": horizon_s,
        "vector": slot_vector(pred),
        "baseline_vector": slot_vector(base),
        "changes": changes,
        "due_at": (t.timestamp() + horizon_s),
    }
    _pending_preds.append(entry)
    # garde les 50 dernières
    if len(_pending_preds) > 50:
        del _pending_preds[:-50]

    return {
        "ok": True,
        "user_id": uid,
        "horizon_s": horizon_s,
        "predicted": pred,
        "changes": changes,
        "calibration": get_calibration(),
        "persisted": False,
    }


def predict_brief_line(user_id: str = "") -> dict[str, Any] | None:
    """Ligne courte pour digest soir (lecture seule). None si rien à dire.

    Si WORLD_PREDICT_ACTIVE=0 : aperçu slots critiques du state courant.
    Si ON : résume les changements prédits (sans WRITE).
    """
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    try:
        if predict_enabled():
            out = predict_state(user_id=uid, horizon_s=600)
            if not out.get("ok"):
                return None
            changes = out.get("changes") or []
            if changes:
                bits = [
                    f"{c.get('slot_id')}→{c.get('predicted')}"
                    for c in changes[:3]
                    if isinstance(c, dict)
                ]
                return {
                    "line": "Prédiction (lecture) : " + ", ".join(bits) + ".",
                    "n_changes": len(changes),
                    "active": True,
                }
            return {
                "line": "Prédiction (lecture) : état stable à court horizon.",
                "n_changes": 0,
                "active": True,
            }
        # Mode soft : signaux machine sans activer le predict complet
        state = build_digital_state(uid)
        slots = state.get("slots") or {}
        alerts: list[str] = []
        for sid, label, thr in (
            ("machine.ram_pct", "RAM", 85),
            ("machine.disk_pct", "disque", 90),
            ("machine.cpu_pct", "CPU", 90),
        ):
            raw = (slots.get(sid) or {}).get("value")
            try:
                val = float(raw) if raw is not None else None
            except (TypeError, ValueError):
                val = None
            if val is not None and val >= thr:
                alerts.append(f"{label} {val:.0f}%")
        if not alerts:
            return None
        return {
            "line": "Signaux machine : " + ", ".join(alerts) + ".",
            "n_changes": len(alerts),
            "active": False,
        }
    except Exception:
        return None


def calibrate_against(
    observed: dict[str, Any],
    *,
    predicted: dict[str, Any] | None = None,
    tol: float = 1e-6,
) -> dict[str, Any]:
    """Ajuste la confiance slot-wise vs observation (correcte → +0.05 / fausse −0.1)."""
    if not predict_enabled():
        return {"ok": False, "error": "WORLD_PREDICT_ACTIVE off"}

    pred_state = predicted
    if pred_state is None and _pending_preds:
        # Reconstruit depuis le dernier vecteur pending (slots via observed order)
        last = _pending_preds[-1]
        pred_state = {
            "slots": {
                sid: {"value": (last.get("vector") or [None] * len(SLOT_ORDER))[i]}
                for i, sid in enumerate(SLOT_ORDER)
            }
        }

    if not pred_state:
        return {"ok": False, "error": "aucune prédiction à calibrer"}

    updates: list[dict[str, Any]] = []
    for sid in SLOT_ORDER:
        obs = _slot_value(observed, sid)
        prv = _slot_value(pred_state, sid)
        if obs is None or prv is None:
            continue
        ok = abs(obs - prv) <= max(tol, abs(obs) * 0.05 + 0.5)
        prev_c = float(_calibration.get(sid, 0.55))
        new_c = prev_c + (0.05 if ok else -0.10)
        new_c = max(0.05, min(0.95, new_c))
        _calibration[sid] = round(new_c, 4)
        updates.append(
            {
                "slot_id": sid,
                "ok": ok,
                "observed": obs,
                "predicted": prv,
                "confidence": _calibration[sid],
            }
        )

    n_ok = sum(1 for u in updates if u["ok"])
    return {
        "ok": True,
        "n": len(updates),
        "n_correct": n_ok,
        "accuracy": round(n_ok / len(updates), 3) if updates else None,
        "updates": updates,
        "calibration": get_calibration(),
    }
