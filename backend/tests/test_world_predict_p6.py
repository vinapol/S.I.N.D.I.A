"""P6 — prédiction d'état + calibration (MVP)."""

from __future__ import annotations

import importlib
from datetime import datetime, timezone

import world.predict as pred
from world.digital_state import build_digital_state


FIXED_T = datetime(2026, 11, 29, 19, 0, 0, tzinfo=timezone.utc)


def test_default_off_without_env_var(monkeypatch):
    """Sans WORLD_PREDICT_ACTIVE : réponse contient WORLD_PREDICT_ACTIVE off."""
    monkeypatch.delenv("WORLD_PREDICT_ACTIVE", raising=False)
    mod = importlib.reload(pred)
    try:
        out = mod.predict_state(user_id="moise")
        assert "WORLD_PREDICT_ACTIVE off" in (out.get("error") or "")
        assert out.get("skipped") or out.get("ok") is False
    finally:
        importlib.reload(pred)
        pred.clear_predict_state()

LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {
        "mesures": [
            {
                "metrique": "cpu_pct",
                "valeur": 95.0,
                "unite": "%",
                "anomalie": True,
                "mesure_at": FIXED_T.isoformat(),
                "source": "machine",
            }
        ],
        "causal": {},
    },
    "memoire": {"faits_recents": []},
    "code": {"exploration": {}},
    "mail": {"pending": 1, "promo": 0, "utile": 1},
    "graphe": {},
}


def setup_function():
    pred.clear_predict_state()


def test_predict_skipped_when_off(monkeypatch):
    monkeypatch.setattr(pred, "WORLD_PREDICT_ACTIVE", False)
    out = pred.predict_state(user_id="moise")
    assert out.get("skipped") or out.get("ok") is False


def test_predict_and_calibrate(monkeypatch):
    monkeypatch.setattr(pred, "WORLD_PREDICT_ACTIVE", True)
    import world.event_rules as er

    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    er.clear_antispam()

    base = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    out = pred.predict_state(base, user_id="moise", horizon_s=60, now=FIXED_T)
    assert out["ok"]
    assert out["predicted"]["slots"]["machine.cpu_pct"]["value"] is not None
    # cpu_hot propose clamp → prédiction peut baisser le slot
    assert isinstance(out.get("changes"), list)

    # Calibration : observation = prédiction → accuracy haute
    cal = pred.calibrate_against(out["predicted"], predicted=out["predicted"])
    assert cal["ok"] and cal["n"] >= 1
    assert cal["accuracy"] == 1.0

    # Observation divergente sur un slot
    observed = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    fake_pred = {
        "slots": {
            sid: {"value": 0.0}
            for sid in observed["slots"]
        }
    }
    cal2 = pred.calibrate_against(observed, predicted=fake_pred)
    assert cal2["ok"]
    assert cal2["n_correct"] < cal2["n"]
