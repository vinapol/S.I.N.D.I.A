"""P4 — simulateur multi-slots / contrefactuels numériques."""

from __future__ import annotations

from datetime import datetime, timezone

from world.digital_state import build_digital_state
from world.simulate import simulate_digital


FIXED_T = datetime(2026, 11, 29, 17, 0, 0, tzinfo=timezone.utc)

LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {
        "mesures": [
            {
                "metrique": "cpu_pct",
                "valeur": 40.0,
                "unite": "%",
                "anomalie": False,
                "mesure_at": FIXED_T.isoformat(),
                "source": "machine",
            },
            {
                "metrique": "reachable",
                "valeur": 1.0,
                "unite": "bool",
                "anomalie": False,
                "mesure_at": FIXED_T.isoformat(),
                "source": "reseau",
            },
        ],
        "causal": {},
    },
    "memoire": {"faits_recents": []},
    "code": {"exploration": {}},
    "mail": {"pending": 0, "promo": 0, "utile": 0},
    "graphe": {},
}


def test_simulate_digital_multi_overrides(monkeypatch):
    import world.event_rules as er

    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    er.clear_antispam()
    base = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    out = simulate_digital(
        "moise",
        overrides={
            "mail.utile_pending": 3.0,
            "network.reachable": 0.0,
            "machine.cpu_pct": 95.0,
        },
        base_state=base,
        run_causal=False,
    )
    assert out["ok"] and out["persisted"] is False
    assert out["mode"] == "digital_multi_slot"
    assert len(out["overrides"]) == 3
    assert out["declenchements"] >= 1
    kinds = {e.get("kind") for e in out["timeline"]}
    assert "contrefactuel" in kinds
    assert "event_rule" in kinds


def test_simulate_digital_from_text():
    base = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    out = simulate_digital(
        "moise",
        text="et si le cpu depasse 92",
        base_state=base,
        run_event_rules=True,
        run_causal=False,
    )
    assert out["ok"]
    assert out["overrides"][0]["slot_id"] == "machine.cpu_pct"
    assert out["overrides"][0]["value"] == 92.0
