"""P6b — planning_priority : refus humains seulement, demi-vie, plancher 0,25."""

from __future__ import annotations

import pytest

import world.action_stats as st
from world.decision import apply_planning_priority

DAY = 24 * 3600.0
T0 = 1_800_000_000.0
UID = "test-planning-decay"


@pytest.fixture(autouse=True)
def _memory(monkeypatch):
    st.set_stats_backend("memory")
    st.clear_memory()
    monkeypatch.setenv("PLANNING_DECAY_DAYS", "14")
    yield
    st.clear_memory()


def _outcome(klass, *, real=True):
    return {
        "real": real,
        "status": "success",
        "checks": [],
        "comparison": {"class": klass, "surprise_bits": 0.1},
    }


def test_only_human_refusals_affect_planning_score():
    for _ in range(5):
        st.record_outcome(UID, "lancer_tests", _outcome("confirmed"), now=T0)
    base = st.planning_priority(UID, "lancer_tests", now=T0)
    assert base["has_data"] is False  # aucun refus humain
    assert base["score"] == pytest.approx(st.ACCEPT_PRIOR)

    # Échecs d'exécution / modèle : pas de levier sur le score de planif
    for _ in range(4):
        st.record_outcome(UID, "lancer_tests", _outcome("run_failed"), now=T0)
    for _ in range(3):
        st.record_outcome(UID, "lancer_tests", _outcome("contradicted"), now=T0)
    after_fail = st.planning_priority(UID, "lancer_tests", now=T0)
    assert after_fail["score"] == pytest.approx(base["score"])
    assert after_fail["has_data"] is False
    # Diagnostic : exécution baissée, mais hors score
    assert after_fail["execution"] < base["execution"]

    for _ in range(3):
        st.record_decision(UID, "lancer_tests", accepted=False, now=T0)
    refused = st.planning_priority(UID, "lancer_tests", now=T0)
    assert refused["has_data"] is True
    assert refused["score"] < base["score"]
    assert refused["k_rejected"] == pytest.approx(3.0)
    assert any("refus" in r for r in refused["reasons"])


def test_planning_decay_half_life_14_days(monkeypatch):
    monkeypatch.setenv("PLANNING_DECAY_DAYS", "14")
    for _ in range(4):
        st.record_decision(UID, "creer_note", accepted=False, now=T0)
    at_t0 = st.planning_priority(UID, "creer_note", now=T0)
    assert at_t0["k_rejected"] == pytest.approx(4.0)
    assert at_t0["decay_days"] == pytest.approx(14.0)

    half = st.planning_priority(UID, "creer_note", now=T0 + 14 * DAY)
    assert half["k_rejected"] == pytest.approx(2.0, abs=1e-3)
    assert half["n_decided"] == pytest.approx(2.0, abs=1e-3)
    # Moins de poids → préférence remonte vers le prior
    assert half["preference"] > at_t0["preference"]


def test_planning_priority_floor_025():
    for _ in range(30):
        st.record_decision(UID, "creer_note", accepted=False, now=T0)
    pri = st.planning_priority(UID, "creer_note", now=T0)
    assert pri["score"] < 0.25

    moves = [
        {
            "id": "x",
            "score": 1.0,
            "eu": 100.0,
            "goal": "créer une note floor : x",
            "action": "ensure_world_plan",
        }
    ]
    ranked = apply_planning_priority(UID, moves, now=T0)
    assert ranked[0]["priority_factor"] >= 0.25
    assert ranked[0]["score"] >= 0.25
    assert ranked[0]["priority_factor"] == pytest.approx(0.25)
