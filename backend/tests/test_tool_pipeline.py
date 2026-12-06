"""S7 — tool pipeline, export forbidden check, mark_weakness_verified."""

from __future__ import annotations

import pytest

import self_improve.config as cfg
import self_improve.weaknesses as weak
from self_improve.tool_pipeline import (
    export_patch_safe,
    mark_weakness_verified,
    run_tool_pipeline,
)


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("IDE_ENABLED", "0")
    weak.set_backend("memory")
    weak.clear_memory()
    cfg.refresh()
    yield
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


PROPOSAL = {
    "weakness": {"id": "x", "module": "recall", "symptom": "oublis"},
    "cause": "top-k trop bas",
    "candidate_lib": {
        "name": "rank-bm25",
        "version": "0.2.2",
        "license": "Apache-2.0",
    },
    "expected_gain": {"metric": "score", "delta": 0.05},
}


def test_pipeline_requires_hitl_approval():
    out = run_tool_pipeline("test-pipe", PROPOSAL, approved=False)
    assert out["ok"] is False
    assert out["needs_hitl"] is True


def test_pipeline_eval_and_export():
    out = run_tool_pipeline(
        "test-pipe",
        PROPOSAL,
        approved=True,
        patch_paths=["tools/user/rank_helper.py"],
        fake_metrics={"score": 0.9, "pass_rate": 0.9},
    )
    assert out["ok"] is True
    assert out["code_forge_hot_path"] is False
    assert out["better_than_baseline"] is True
    assert out["export"]["ok"] is True
    assert out["export"]["needs_hitl"] is True
    assert out["install_hitl"]["needs_hitl"] is True


def test_export_uses_forbidden_check():
    bad = export_patch_safe(
        ["self_improve/eval_sets/manifest.json", "auth/tokens.py"],
        user_id="test-pipe",
    )
    assert bad["ok"] is False
    assert bad["forbidden"]

    good = export_patch_safe(
        ["tools/user/ok_tool.py"],
        user_id="test-pipe",
        patch_text="+def ok():\n+    return 1\n",
    )
    assert good["ok"] is True
    assert good["needs_hitl"] is True


def test_mark_weakness_verified_requires_gain():
    created = weak.create_faiblesse(
        "test-pipe",
        module="recall",
        symptom="oublis",
        statut="corrigee",
        pr_number=None,
    )
    fid = created["faiblesse"]["id"]

    refused = mark_weakness_verified(
        "test-pipe",
        fid,
        pr_number=42,
        predicted_gain=0.1,
        observed_gain=-0.01,
    )
    assert refused["ok"] is False
    assert refused["error"] == "telemetry_no_gain"

    low = mark_weakness_verified(
        "test-pipe",
        fid,
        pr_number=42,
        predicted_gain=0.1,
        observed_gain=0.01,  # < 0.5 * 0.1
    )
    assert low["ok"] is False
    assert low["error"] == "gain_below_prediction"

    ok = mark_weakness_verified(
        "test-pipe",
        fid,
        pr_number=42,
        predicted_gain=0.1,
        observed_gain=0.08,
    )
    assert ok["ok"] is True
    assert ok["verified"] is True
    assert ok["faiblesse"]["statut"] == "verifiee"
    assert ok["faiblesse"]["pr_number"] == 42
