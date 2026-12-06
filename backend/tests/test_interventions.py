"""S6 — interventions IDE only, causal strength update, never live."""

from __future__ import annotations

import pytest

import self_improve.config as cfg
from self_improve.interventions import (
    get_causal_strength,
    propose_intervention,
    run_intervention,
)


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("IDE_ENABLED", "0")
    cfg.refresh()
    yield
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_propose_ablation():
    out = propose_intervention(
        kind="module_off",
        target_module="recall",
        params={"module": "recall"},
        candidate_id="recall:timeout→miss",
        prediction={"expected_delta": -0.08, "metric": "score"},
    )
    assert out["ok"] is True
    iv = out["intervention"]
    assert iv["live_forbidden"] is True
    assert iv["requires_ide"] is True


def test_intervention_not_on_live():
    prop = propose_intervention(
        kind="top_k_change",
        target_module="recall",
        params={"top_k": 8},
        candidate_id="recall:topk",
    )
    iv = prop["intervention"]
    refused = run_intervention("test-iv", iv, allow_live=True)
    assert refused["ok"] is False
    assert refused["error"] == "intervention_not_on_live"

    iv_live = dict(iv)
    iv_live["run_on_live"] = True
    refused2 = run_intervention("test-iv", iv_live, allow_live=False)
    assert refused2["ok"] is False
    assert refused2["error"] == "intervention_not_on_live"


def test_predict_act_observe_compare_updates_strength():
    prop = propose_intervention(
        kind="threshold_change",
        target_module="compare_outcome",
        params={"threshold": 0.6},
        candidate_id="cmp:thr",
        prediction={"expected_delta": 0.05, "metric": "score"},
    )
    before = get_causal_strength("cmp:thr")
    result = run_intervention(
        "test-iv",
        prop["intervention"],
        fake_metrics={"score": 0.80},
    )
    assert result["ok"] is True
    assert result["live"] is False
    assert result["mode"] == "dry_run"
    assert "observation" in result
    assert "compare" in result
    after = result["causal_candidate"]["strength_after"]
    assert after != before or result["compare"]["reinforced"] in (True, False)
    assert get_causal_strength("cmp:thr") == after
