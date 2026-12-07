"""Apprentissage de seuils : stump, HITL, repli mémoire, pas de boucle."""

from __future__ import annotations

import pytest

import world.action_stats as st
import world.threshold_learning as thr
from world.action_models import build_action
from world.monde import Action, Atom, Monde, assemble, applicable
from world.monde_hitl import (
    clear_proposals,
    decide_proposal,
    list_proposals,
    set_queue_backend,
    submit_action,
)
from world.prediction import predict

DAY = 24 * 3600.0
T0 = 1_800_000_000.0
UID = "test-threshold-user"


@pytest.fixture(autouse=True)
def _iso(monkeypatch):
    thr.set_backend("memory")
    thr.clear_memory()
    st.set_stats_backend("memory")
    st.clear_memory()
    set_queue_backend("memory")
    clear_proposals()

    # Tests : simuler assemble_live via la prediction fournie (prod ignore client).
    def _from_prediction(user_id, slot, prediction=None):
        return thr._before_slot(prediction, slot)

    monkeypatch.setattr(thr, "_trial_slot_value", _from_prediction)
    yield
    thr.clear_memory()
    st.clear_memory()
    clear_proposals()


def _trial(value: float, ok: bool, at: float = T0) -> dict:
    return {
        "user_id": UID,
        "action": "lancer_tests",
        "tunable_key": "ram_max",
        "slot": "machine.ram_pct",
        "value": value,
        "ok": ok,
        "at": at,
    }


def _clean_split():
    """6 succès à RAM=20, 4 échecs à RAM=80 → seuil milieu 50, cmp lt."""
    rows = [_trial(20.0, True) for _ in range(6)]
    rows += [_trial(80.0, False) for _ in range(4)]
    return rows


def test_stump_deterministic_clean_split():
    rows = _clean_split()
    a = thr.find_threshold(rows, "lt", min_value=10, max_value=95, unit_fr="%", now=T0)
    b = thr.find_threshold(rows, "lt", min_value=10, max_value=95, unit_fr="%", now=T0)
    assert a is not None and b is not None
    assert a == b
    assert a["value"] == pytest.approx(50.0)
    assert a["gap"] >= 0.4
    assert a["n_ok_side"] == pytest.approx(6)
    assert a["k_ok_side"] == pytest.approx(6)
    assert a["n_other"] == pytest.approx(4)


def test_minima_respected():
    nine = [_trial(20.0, True) for _ in range(5)] + [_trial(80.0, False) for _ in range(4)]
    assert thr.find_threshold(nine, "lt", min_value=10, max_value=95, now=T0) is None
    one_side = [_trial(20.0, True) for _ in range(7)] + [_trial(20.0, False) for _ in range(3)]
    assert thr.find_threshold(one_side, "lt", min_value=10, max_value=95, now=T0) is None
    # Écart faible : succès des deux côtés
    weak = [_trial(20.0, True) for _ in range(5)] + [_trial(80.0, True) for _ in range(3)]
    weak += [_trial(20.0, False) for _ in range(1)] + [_trial(80.0, False) for _ in range(1)]
    found = thr.find_threshold(weak, "lt", min_value=10, max_value=95, now=T0)
    assert found is None or found["gap"] < 0.4


def test_decay_via_now():
    rows = _clean_split()
    # Vieillir de 30 j : poids ÷2 → n_total ≈ 5 < 10
    assert thr.find_threshold(rows, "lt", min_value=10, max_value=95, now=T0 + 30 * DAY) is None
    assert thr.find_threshold(rows, "lt", min_value=10, max_value=95, now=T0) is not None


def test_run_failed_and_unverifiable_skip_trials():
    pred = {
        "before": [
            {
                "domain": "digital",
                "pred": "slot",
                "args": ["machine.ram_pct"],
                "present": True,
                "value": "40",
            }
        ]
    }
    for klass in ("run_failed", "unverifiable"):
        out = thr.maybe_propose_thresholds(
            UID,
            "lancer_tests",
            outcome={
                "real": True,
                "comparison": {"class": klass},
            },
            prediction=pred,
            now=T0,
        )
        assert out.get("skipped") == klass
    assert thr.list_trials(UID, "lancer_tests") == []


def _before(value: str = "20") -> dict:
    """Valeur déjà dans le split (20/80) pour ne pas déplacer le seuil."""
    return {
        "before": [
            {
                "domain": "digital",
                "pred": "slot",
                "args": ["machine.ram_pct"],
                "present": True,
                "value": value,
            }
        ]
    }


def _seed_trials_and_propose():
    for row in _clean_split():
        thr.record_trial(
            UID,
            "lancer_tests",
            "ram_max",
            "machine.ram_pct",
            row["value"],
            row["ok"],
            now=T0,
            server_side=True,
        )
    return thr.maybe_propose_thresholds(
        UID,
        "lancer_tests",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction=_before("20"),
        now=T0,
    )


def test_proposal_queued_once_no_duplicate():
    first = _seed_trials_and_propose()
    assert first["proposed"] is True
    pending = list_proposals(UID)["data"]
    assert len([p for p in pending if p["name"] == "ajuster_seuil"]) == 1
    # Même seuil déjà pending → pas de doublon
    again = thr.maybe_propose_thresholds(
        UID,
        "lancer_tests",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction=_before("20"),
        now=T0,
    )
    assert again["proposed"] is False
    assert len([p for p in list_proposals(UID)["data"] if p["name"] == "ajuster_seuil"]) == 1


def test_nothing_written_before_approval():
    _seed_trials_and_propose()
    assert thr.get_active_param(UID, "lancer_tests", "ram_max") is None
    assert build_action("lancer_tests", user_id=UID).preconditions == ()


def test_approval_activates_and_gates_action():
    queued = _seed_trials_and_propose()
    pid = queued["proposal"]["id"]
    decided = decide_proposal(UID, pid, accept=True, writers={})
    assert decided["ok"] is True
    assert decided["outcome"]["status"] == "success"
    active = thr.get_active_param(UID, "lancer_tests", "ram_max")
    assert active is not None and active["status"] == "active"
    assert active["value"] == pytest.approx(50.0)
    action = build_action(
        "lancer_tests",
        add=(Atom("digital", "report", ("t.py",), ""),),
        user_id=UID,
    )
    assert action.preconditions and action.preconditions[0].cmp == "lt"
    low = assemble(digital={"slots": {"machine.ram_pct": {"id": "machine.ram_pct", "value": 20, "confidence": 1}}})
    high = assemble(digital={"slots": {"machine.ram_pct": {"id": "machine.ram_pct", "value": 90, "confidence": 1}}})
    assert applicable(low, action)[0] is True
    assert applicable(high, action)[0] is False


def test_rejection_cooldown_keeps_active_and_preference_only(monkeypatch):
    # Aligner l'horloge HITL (record_decision) sur T0 pour lire sans décroissance.
    monkeypatch.setenv("SINDIA_NOW", "2027-01-15T08:00:00+00:00")
    thr.activate_param(
        UID,
        "lancer_tests",
        "ram_max",
        slot="machine.ram_pct",
        cmp="lt",
        value=80,
        now=T0,
    )
    before_model = st.action_stats(UID, "ajuster_seuil", now=T0)["action_stats"]["model_mean"]
    for row in _clean_split():
        thr.record_trial(
            UID,
            "lancer_tests",
            "ram_max",
            "machine.ram_pct",
            row["value"],
            row["ok"],
            now=T0,
            server_side=True,
        )
    prop = thr.maybe_propose_thresholds(
        UID,
        "lancer_tests",
        outcome={"real": True, "comparison": {"class": "partial"}},
        prediction=_before("20"),
        now=T0,
    )
    assert prop["proposed"] is True
    decide_proposal(UID, prop["proposal"]["id"], accept=False)
    active = thr.get_active_param(UID, "lancer_tests", "ram_max")
    assert active is not None and float(active["value"]) == 80.0
    top = st.action_stats(UID, "ajuster_seuil", now=T0)["action_stats"]
    assert top["k_rejected"] == pytest.approx(1, abs=1e-3)
    assert top["n_decided"] == pytest.approx(1, abs=1e-3)
    assert top["model_mean"] == before_model
    # Re-ensemencer pour que le stump reste valide malgré la décroissance.
    for row in _clean_split():
        thr.record_trial(
            UID,
            "lancer_tests",
            "ram_max",
            "machine.ram_pct",
            row["value"],
            row["ok"],
            now=T0 + 7 * DAY,
            server_side=True,
        )
    again = thr.maybe_propose_thresholds(
        UID,
        "lancer_tests",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction=_before("20"),
        now=T0 + 7 * DAY,
    )
    assert again["proposed"] is False
    for row in _clean_split():
        thr.record_trial(
            UID,
            "lancer_tests",
            "ram_max",
            "machine.ram_pct",
            row["value"],
            row["ok"],
            now=T0 + 15 * DAY,
            server_side=True,
        )
    later = thr.maybe_propose_thresholds(
        UID,
        "lancer_tests",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction=_before("20"),
        now=T0 + 15 * DAY,
    )
    assert later["proposed"] is True


def test_no_learning_loop_on_ajuster_seuil():
    out = thr.maybe_propose_thresholds(
        UID,
        "ajuster_seuil",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction={},
        now=T0,
    )
    assert out["skipped"] == "ajuster_seuil"
    assert thr.list_trials(UID) == []


def test_memory_fallback_when_postgres_fails(monkeypatch):
    thr.set_backend("auto")
    set_queue_backend("auto")

    def boom():
        raise RuntimeError("pas de Postgres")

    monkeypatch.setattr(thr, "_pg_conn", boom)
    try:
        res = thr.record_trial(
            UID, "lancer_tests", "ram_max", "machine.ram_pct", 40.0, True, now=T0,
            server_side=True,
        )
        assert res["store"] == "memory"
        assert len(thr.list_trials(UID)) == 1
    finally:
        set_queue_backend("memory")
        thr.set_backend("memory")


def test_postgres_upsert_sql(monkeypatch):
    calls = []

    class Conn:
        def execute(self, sql, params=None):
            calls.append((sql, params))
            return self

        def fetchall(self):
            return []

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    thr.set_backend("auto")
    set_queue_backend("auto")
    monkeypatch.setattr(thr, "_pg_conn", lambda: Conn())
    try:
        res = thr.activate_param(
            UID,
            "lancer_tests",
            "ram_max",
            slot="machine.ram_pct",
            cmp="lt",
            value=55,
            now=T0,
        )
    finally:
        set_queue_backend("memory")
        thr.set_backend("memory")
    assert res["store"] == "postgres"
    sql, params = calls[-1]
    assert "ON CONFLICT (user_id, action, tunable_key)" in sql
    assert params[0] == UID
    assert params[1] == "lancer_tests"
    assert params[2] == "ram_max"


def test_predict_includes_tunable_slots_in_before():
    monde = assemble(
        digital={
            "slots": {
                "machine.ram_pct": {"id": "machine.ram_pct", "value": 44, "confidence": 1}
            }
        }
    )
    action = build_action("lancer_tests", add=(Atom("digital", "report", ("t.py",), ""),))
    pred = predict(monde, action, now=T0)
    assert pred is not None
    slots = [
        row
        for row in pred["before"]
        if row.get("pred") == "slot" and (row.get("args") or [None])[0] == "machine.ram_pct"
    ]
    assert slots and slots[0]["present"] is True
    assert str(slots[0]["value"]) in {"44", "44.0"}


def test_integration_hitl_with_mocked_executor(monkeypatch):
    """Boucle complète : essais → proposition → approbation → précondition."""
    for row in _clean_split():
        thr.record_trial(
            UID,
            "explorer_code",
            "cpu_max",
            "machine.cpu_pct",
            row["value"],
            row["ok"],
            now=T0,
            server_side=True,
        )
    # Forcer le tunable cpu sur explorer_code
    prop = thr.maybe_propose_thresholds(
        UID,
        "explorer_code",
        outcome={"real": True, "comparison": {"class": "confirmed"}},
        prediction={
            "before": [
                {
                    "domain": "digital",
                    "pred": "slot",
                    "args": ["machine.cpu_pct"],
                    "present": True,
                    "value": "20",
                }
            ]
        },
        now=T0,
    )
    assert prop["proposed"] is True
    proposal = prop["proposal"]
    assert proposal["name"] == "ajuster_seuil"
    assert proposal["execution"]["real"] is True
    assert proposal["execution"]["model_only"] is False
    assert "threshold" in (proposal["execution"] or {})
    decided = decide_proposal(UID, proposal["id"], accept=True, writers={})
    assert decided["outcome"]["status"] == "success"
    action = build_action(
        "explorer_code",
        add=(Atom("digital", "slot", ("code.exploration_active",), "1"),),
        user_id=UID,
    )
    assert any(p.args == ("machine.cpu_pct",) for p in action.preconditions)
    # Pas d'écriture silencieuse avant : déjà vérifié ; ici l'active existe.
    assert thr.get_active_param(UID, "explorer_code", "cpu_max") is not None
