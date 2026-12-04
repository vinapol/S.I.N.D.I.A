"""Prédiction physique : simulate_phys + calibration vs observations téléphone/scène.

Hors DigitalState. Compare une projection sandbox à l'attitude / symboles observés.
"""

from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID
from world.phys_state import get_state, simulate_phys

STORE_DIR = Path(
    os.getenv("PHYS_STORE_DIR")
    or (Path(__file__).resolve().parent.parent / "data" / "phys")
)


def _uid(user_id: str | None) -> str:
    return (user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _calib_path(user_id: str) -> Path:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    return STORE_DIR / f"{_uid(user_id)}_phys_calib.json"


def _load_calib(user_id: str) -> dict[str, Any]:
    p = _calib_path(user_id)
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
    return {
        "user_id": _uid(user_id),
        "confidence": 0.55,
        "n_calibrations": 0,
        "pending": None,
        "history": [],
    }


def _save_calib(user_id: str, data: dict[str, Any]) -> None:
    data["user_id"] = _uid(user_id)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    _calib_path(user_id).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def predict_phys(
    user_id: str | None = None,
    *,
    n: int = 60,
    dt: float | None = None,
    store_pending: bool = True,
) -> dict[str, Any]:
    """Projette PhysState courant de n steps (contrefactuel + pending calibration)."""
    uid = _uid(user_id)
    state = get_state(uid)
    sim = simulate_phys(state, n=n, dt=dt)
    summary = sim.get("summary") or {}
    pred = {
        "t0": sim.get("t0"),
        "t1": sim.get("t1"),
        "falling": summary.get("falling") or [],
        "grounded": summary.get("grounded") or [],
        "n_events": summary.get("n_events"),
        "confidence": _load_calib(uid).get("confidence", 0.55),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if store_pending:
        calib = _load_calib(uid)
        calib["pending"] = {
            "pred": pred,
            "bodies": [
                {
                    "id": b["id"],
                    "y": b["y"],
                    "falling": b.get("falling"),
                    "on_ground": b.get("on_ground"),
                }
                for b in ((sim.get("state") or {}).get("bodies") or [])
                if not b.get("static")
            ],
        }
        _save_calib(uid, calib)
    return {
        "ok": True,
        "user_id": uid,
        "prediction": pred,
        "simulate": {
            "scene": sim.get("scene"),
            "n": sim.get("n"),
            "events": (sim.get("events") or [])[:20],
            "summary": summary,
        },
    }


def calibrate_phys(
    user_id: str | None = None,
    *,
    observed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare pending prediction aux observations (PhysState actuel ou phone).

    Score simple : accord falling/grounded + attitude téléphone (tilt fort ⇒
    plus d'instabilité attendue).
    """
    uid = _uid(user_id)
    calib = _load_calib(uid)
    pending = calib.get("pending")
    if not pending:
        return {"ok": False, "error": "pas de prédiction en attente"}

    obs_state = observed
    if obs_state is None:
        obs_state = get_state(uid)

    pred_bodies = {
        b["id"]: b for b in (pending.get("bodies") or []) if isinstance(b, dict)
    }
    matches = 0
    compared = 0
    details: list[dict[str, Any]] = []
    for b in obs_state.get("bodies") or []:
        if b.get("static"):
            continue
        pb = pred_bodies.get(b["id"])
        if not pb:
            continue
        compared += 1
        fall_ok = bool(pb.get("falling")) == bool(b.get("falling"))
        ground_ok = bool(pb.get("on_ground")) == bool(b.get("on_ground"))
        y_err = abs(float(pb.get("y") or 0) - float(b.get("y") or 0))
        ok = fall_ok and ground_ok and y_err < 0.75
        if ok:
            matches += 1
        details.append(
            {
                "id": b["id"],
                "fall_ok": fall_ok,
                "ground_ok": ground_ok,
                "y_err": round(y_err, 3),
                "ok": ok,
            }
        )

    # Signal téléphone : tilt fort ↔ au moins un corps en chute prédit
    phone_bonus = 0.0
    try:
        from world.phys_phone import get_phone_status

        phone = get_phone_status(uid, limit=1)
        last = phone.get("last") or {}
        tilt = last.get("tilt")
        pred_falling = (pending.get("pred") or {}).get("falling") or []
        if tilt is not None and float(tilt) > 0.7 and pred_falling:
            phone_bonus = 0.05
        elif tilt is not None and float(tilt) < 0.25 and not pred_falling:
            phone_bonus = 0.05
    except Exception:
        pass

    ratio = (matches / compared) if compared else 0.5
    conf = float(calib.get("confidence") or 0.55)
    # EMA
    new_conf = max(0.05, min(0.95, 0.7 * conf + 0.3 * ratio + phone_bonus))
    calib["confidence"] = new_conf
    calib["n_calibrations"] = int(calib.get("n_calibrations") or 0) + 1
    hist = list(calib.get("history") or [])
    hist.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "ratio": ratio,
            "confidence": new_conf,
            "compared": compared,
            "matches": matches,
        }
    )
    calib["history"] = hist[-40:]
    calib["pending"] = None
    _save_calib(uid, calib)
    return {
        "ok": True,
        "user_id": uid,
        "ratio": ratio,
        "confidence": new_conf,
        "details": details,
        "phone_bonus": phone_bonus,
    }


def phys_status(user_id: str | None = None) -> dict[str, Any]:
    uid = _uid(user_id)
    calib = _load_calib(uid)
    state = get_state(uid)
    from world.phys_graph import phys_graph_user_id
    from world.phys_phone import get_phone_status

    phone = get_phone_status(uid, limit=5)
    return {
        "ok": True,
        "user_id": uid,
        "graph_user_id": phys_graph_user_id(uid),
        "partition": "phys",
        "scene": state.get("scene"),
        "t": state.get("t"),
        "summary": {
            "falling": [b["id"] for b in (state.get("bodies") or []) if b.get("falling")],
            "grounded": [
                b["id"]
                for b in (state.get("bodies") or [])
                if b.get("on_ground") and not b.get("static")
            ],
        },
        "calibration": {
            "confidence": calib.get("confidence"),
            "n_calibrations": calib.get("n_calibrations"),
            "has_pending": bool(calib.get("pending")),
        },
        "phone": {
            "n_samples": phone.get("n_samples"),
            "last": phone.get("last"),
        },
    }
