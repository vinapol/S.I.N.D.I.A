"""S7 — tool pipeline, export forbidden check, mark_weakness_verified."""

from __future__ import annotations

import pytest

import self_improve.config as cfg
import self_improve.weaknesses as weak
from self_improve.hitl_decisions import (
    approve_decision,
    consume_decision,
    reset_hitl_decisions_for_tests,
)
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
    reset_hitl_decisions_for_tests()
    cfg.refresh()
    yield
    weak.clear_memory()
    reset_hitl_decisions_for_tests()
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


def test_pipeline_requires_hitl_decision():
    out = run_tool_pipeline("test-pipe", PROPOSAL)
    assert out["ok"] is False
    assert out["needs_hitl"] is True


def test_hitl_decision_one_shot():
    patch = "# stub\n"
    paths = ["tools/user/x.py"]
    approved = approve_decision(
        "test-pipe", PROPOSAL, patch_text=patch, patch_paths=paths, human_channel=True
    )
    assert approved["ok"] is True
    token = approved["decision_id"]
    first = consume_decision(
        "test-pipe", token, proposal=PROPOSAL, patch_text=patch, patch_paths=paths
    )
    assert first["ok"] is True
    second = consume_decision(
        "test-pipe", token, proposal=PROPOSAL, patch_text=patch, patch_paths=paths
    )
    assert second["ok"] is False
    assert second["error"] == "already_consumed"


def test_hitl_decision_bound_to_patch():
    """La validation humaine porte sur le patch exact, pas seulement la proposition."""
    paths = ["tools/user/rank_helper.py"]
    good_patch = "--- a/tools/user/rank_helper.py\n+++ b/tools/user/rank_helper.py\n+ok\n"
    evil_patch = "--- a/auth/tokens.py\n+++ b/auth/tokens.py\n+pwn\n"
    approved = approve_decision(
        "test-pipe",
        PROPOSAL,
        patch_text=good_patch,
        patch_paths=paths,
        human_channel=True,
    )
    # Même proposition, autre patch → refus
    bad = consume_decision(
        "test-pipe",
        approved["decision_id"],
        proposal=PROPOSAL,
        patch_text=evil_patch,
        patch_paths=paths,
    )
    assert bad["ok"] is False
    assert bad["error"] == "patch_mismatch"


def test_pipeline_eval_and_export():
    paths = ["tools/user/rank_helper.py"]
    patch = (
        "--- a/tools/user/rank_helper.py\n"
        "+++ b/tools/user/rank_helper.py\n"
        "@@ -0,0 +1 @@\n"
        "+def helper():\n"
        "+    return 1\n"
    )
    approved = approve_decision(
        "test-pipe",
        PROPOSAL,
        patch_text=patch,
        patch_paths=paths,
        human_channel=True,
    )
    out = run_tool_pipeline(
        "test-pipe",
        PROPOSAL,
        decision_id=approved["decision_id"],
        patch_paths=paths,
        patch_text=patch,
        _testing={"fake_metrics": {"score": 0.9, "pass_rate": 0.9}},
    )
    assert out["ok"] is True
    assert out["code_forge_hot_path"] is False
    assert out["better_than_baseline"] is True
    assert out["export"]["ok"] is True
    assert out["export"]["needs_hitl"] is True
    assert out["install_hitl"]["needs_hitl"] is True


def test_fake_metrics_outside_pytest_refused(monkeypatch):
    """Hors contexte pytest, un kw fake_metrics ne force pas le score."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    paths = ["tools/user/rank_helper.py"]
    patch = (
        "--- a/tools/user/rank_helper.py\n"
        "+++ b/tools/user/rank_helper.py\n"
        "@@ -0,0 +1 @@\n"
        "+x\n"
    )
    approved = approve_decision(
        "test-pipe", PROPOSAL, patch_text=patch, patch_paths=paths, human_channel=True
    )
    import self_improve.tool_pipeline as tp
    import self_improve.eval_harness as eh

    monkeypatch.setattr(tp, "_testing_context", lambda: False)
    monkeypatch.setattr(eh, "_testing_context", lambda: False)
    out = run_tool_pipeline(
        "test-pipe",
        PROPOSAL,
        decision_id=approved["decision_id"],
        patch_paths=paths,
        patch_text=patch,
        _testing={"fake_metrics": {"score": 0.99, "pass_rate": 1.0}},
    )
    # Soit refus fake_metrics, soit eval sans flag fake
    if not out.get("ok"):
        assert out.get("error") == "fake_metrics_forbidden"
    elif out.get("eval"):
        assert out["eval"].get("fake") is not True



def test_export_uses_forbidden_check():
    bad = export_patch_safe(
        ["self_improve/eval_sets/manifest.json", "auth/tokens.py"],
        user_id="test-pipe",
    )
    assert bad["ok"] is False
    assert bad["forbidden"]

    # Diff smuggling: declared safe path but patch touches auth
    smuggle = export_patch_safe(
        ["tools/user/ok_tool.py"],
        user_id="test-pipe",
        patch_text=(
            "--- a/auth/tokens.py\n"
            "+++ b/auth/tokens.py\n"
            "@@ -1 +1 @@\n"
            "-x\n"
            "+y\n"
        ),
    )
    assert smuggle["ok"] is False

    good = export_patch_safe(
        ["tools/user/ok_tool.py"],
        user_id="test-pipe",
        patch_text=(
            "--- a/tools/user/ok_tool.py\n"
            "+++ b/tools/user/ok_tool.py\n"
            "@@ -1 +1 @@\n"
            "+def ok():\n"
            "+    return 1\n"
        ),
    )
    assert good["ok"] is True
    assert good["needs_hitl"] is True


def test_export_refuses_empty_diff_paths():
    out = export_patch_safe(
        ["tools/user/ok_tool.py"],
        user_id="test-pipe",
        patch_text="not a unified diff at all\njust noise\n",
    )
    assert out["ok"] is False
    assert out["error"] == "empty_diff_paths"


def test_export_refuses_declared_absent_from_diff():
    out = export_patch_safe(
        ["tools/user/declared.py", "tools/user/other.py"],
        user_id="test-pipe",
        patch_text=(
            "--- a/tools/user/declared.py\n"
            "+++ b/tools/user/declared.py\n"
            "@@ -1 +1 @@\n"
            "+only one file\n"
        ),
    )
    assert out["ok"] is False
    assert out["error"] == "declared_paths_absent_from_diff"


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
