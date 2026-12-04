"""WORLD_STATUS — rappel chat état du monde numérique."""

from __future__ import annotations

from input.parse_guard import correct_intent, fast_path
from world.world_status import format_world_status


def test_fast_path_etat_du_monde():
    hit = fast_path("où en est le monde ?")
    assert hit is not None
    assert hit[0] == "WORLD_STATUS"


def test_fast_path_digital_state():
    hit = fast_path("montre l'état du monde")
    assert hit is not None
    assert hit[0] == "WORLD_STATUS"


def test_fast_path_world_model_plan():
    hit = fast_path("où en es-tu sur le plan world model ?")
    assert hit is not None
    assert hit[0] == "WORLD_MODEL_PLAN"


def test_correct_intent_rescues_chitchat():
    intent, _ = correct_intent("état du monde numérique", "CHITCHAT", {})
    assert intent == "WORLD_STATUS"


def test_correct_intent_world_model_plan():
    intent, _ = correct_intent(
        "où en es-tu techniquement sur plan-world-model.md et DigitalState ?",
        "DAY_STATUS",
        {},
    )
    assert intent == "WORLD_MODEL_PLAN"


def test_format_world_status_readable(monkeypatch):
    monkeypatch.setattr(
        "world.digital_state.digital_state_enabled",
        lambda: True,
    )
    monkeypatch.setattr(
        "world.digital_state.build_digital_state",
        lambda uid: {
            "slots": {
                "mail.utile_pending": {
                    "value": 2.0,
                    "unit": "count",
                    "observed": True,
                },
                "network.reachable": {
                    "value": 1.0,
                    "unit": "bool",
                    "observed": True,
                },
            },
            "summary": {"n_observed": 2, "n_slots": 10},
        },
    )
    text = format_world_status("moise")
    assert "État du monde" in text
    assert "mail" in text.lower()
    assert "2" in text
