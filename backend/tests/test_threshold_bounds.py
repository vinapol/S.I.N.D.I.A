"""#47 — bornes de seuil, `_proof` absent des réponses, essais client ignorés."""

from __future__ import annotations

import pytest

import world.threshold_learning as thr
from world.action_models import get_model
from world.executors import _preview_threshold, _run_threshold


@pytest.fixture(autouse=True)
def _iso():
    thr.set_backend("memory")
    thr.clear_memory()
    yield
    thr.clear_memory()


def test_clamp_threshold_min_max_and_step():
    assert thr.clamp_threshold(200, min_value=10, max_value=95) == 95
    assert thr.clamp_threshold(0, min_value=10, max_value=95) == 10
    # Pas maximal depuis current=50, max_step=10 → [40, 60]
    assert thr.clamp_threshold(
        90, min_value=10, max_value=95, current=50, max_step=10
    ) == 60
    assert thr.clamp_threshold(
        5, min_value=10, max_value=95, current=50, max_step=10
    ) == 40


def test_tunables_expose_max_step():
    model = get_model("lancer_tests")
    assert model is not None
    ram = next(t for t in model.tunables if t.key == "ram_max")
    assert ram.min_value == 10.0
    assert ram.max_value == 95.0
    assert ram.max_step > 0


def test_client_declared_trial_ignored():
    before = thr.list_trials("u-t", "lancer_tests", "ram_max")
    out = thr.record_trial(
        "u-t",
        "lancer_tests",
        "ram_max",
        "machine.ram_pct",
        12.0,
        True,
        server_side=False,
    )
    assert out["ok"] is False
    assert out.get("ignored") is True
    after = thr.list_trials("u-t", "lancer_tests", "ram_max")
    assert len(after) == len(before)


def test_server_trial_counts():
    out = thr.record_trial(
        "u-t",
        "lancer_tests",
        "ram_max",
        "machine.ram_pct",
        20.0,
        True,
        server_side=True,
    )
    assert out["ok"] is True
    rows = thr.list_trials("u-t", "lancer_tests", "ram_max")
    assert len(rows) == 1


def test_proof_never_in_preview_or_run_payload():
    thr._set_proof(
        {
            "action": "lancer_tests",
            "tunable_key": "ram_max",
            "slot": "machine.ram_pct",
            "cmp": "lt",
            "old": 50.0,
            "new": 40.0,
            "n_ok_side": 6,
            "k_ok_side": 6,
            "n_other": 4,
            "k_other": 0,
            "n_trials": 10,
            "unit_fr": "%",
            "_proof": "secret",
        }
    )
    preview = _preview_threshold("ajuster_seuil", "u-t", {"payload": {}})
    blob = str(preview)
    assert "_proof" not in blob
    assert "_proof" not in (preview.get("payload") or {})
    assert "_proof" not in (preview.get("threshold") or {})

    # Current serveur (ignore payload.old mensonger)
    thr.activate_param(
        "u-t",
        "lancer_tests",
        "ram_max",
        slot="machine.ram_pct",
        cmp="lt",
        value=50.0,
    )
    run = _run_threshold(
        {
            "user_id": "u-t",
            "proposal_id": "p1",
            "payload": {
                "action": "lancer_tests",
                "tunable_key": "ram_max",
                "slot": "machine.ram_pct",
                "cmp": "lt",
                "old": 99.0,  # spoof client — ignoré
                "new": 5.0,  # hors min et hors pas
                "_proof": "leak",
            },
            "threshold": {"old": 99.0, "new": 5.0, "_proof": "leak"},
        }
    )
    assert run["ok"] is True
    assert "_proof" not in run
    param = run.get("param") or {}
    assert "_proof" not in param
    # min=10, current serveur=50, max_step≈21.25 → floor around 28.75 or min path
    val = float(param["value"])
    assert 10.0 <= val <= 95.0
    assert val >= 50.0 - get_model("lancer_tests").tunables[0].max_step - 1e-6


def test_public_threshold_detail_strips_internal():
    raw = {
        "action": "lancer_tests",
        "tunable_key": "ram_max",
        "new": 40,
        "_proof": {"secret": 1},
        "extra": "nope",
    }
    pub = thr.public_threshold_detail(raw)
    assert "_proof" not in pub
    assert "extra" not in pub
    assert pub["new"] == 40
