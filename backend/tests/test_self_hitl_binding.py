"""HITL self-improve : décision liée au patch + chemins, human_channel obligatoire."""

from __future__ import annotations

import inspect

import pytest

from self_improve.hitl_decisions import (
    approve_decision,
    consume_decision,
    reset_hitl_decisions_for_tests,
)
from self_improve.tool_pipeline import export_patch_safe, run_tool_pipeline
import self_improve.config as cfg


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("IDE_ENABLED", "0")
    reset_hitl_decisions_for_tests()
    cfg.refresh()
    yield
    reset_hitl_decisions_for_tests()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


PROPOSAL = {
    "weakness": {"id": "x", "module": "recall"},
    "candidate_lib": {"name": "rank-bm25", "version": "0.2.2", "license": "Apache-2.0"},
}


def test_human_channel_has_no_default():
    sig = inspect.signature(approve_decision)
    param = sig.parameters["human_channel"]
    assert param.default is inspect.Parameter.empty


def test_approve_without_human_channel_raises_typeerror():
    with pytest.raises(TypeError):
        approve_decision("u", PROPOSAL, patch_text="x", patch_paths=["tools/user/a.py"])


def test_llm_channel_refused():
    out = approve_decision(
        "u",
        PROPOSAL,
        human_channel=False,
        patch_text="+x\n",
        patch_paths=["tools/user/a.py"],
    )
    assert out["ok"] is False
    assert out["error"] == "human_channel_required"


def test_approve_a_export_b_refused():
    """Approuver le patch A puis consommer / exporter B → refus."""
    paths_a = ["tools/user/a.py"]
    paths_b = ["tools/user/b.py"]
    patch_a = "--- a/tools/user/a.py\n+++ b/tools/user/a.py\n+A\n"
    patch_b = "--- a/tools/user/b.py\n+++ b/tools/user/b.py\n+B\n"
    approved = approve_decision(
        "u-hitl",
        PROPOSAL,
        human_channel=True,
        patch_text=patch_a,
        patch_paths=paths_a,
    )
    assert approved["ok"] is True

    bad_patch = consume_decision(
        "u-hitl",
        approved["decision_id"],
        proposal=PROPOSAL,
        patch_text=patch_b,
        patch_paths=paths_a,
    )
    assert bad_patch["ok"] is False
    assert bad_patch["error"] == "patch_mismatch"

    approved2 = approve_decision(
        "u-hitl",
        PROPOSAL,
        human_channel=True,
        patch_text=patch_a,
        patch_paths=paths_a,
    )
    bad_paths = consume_decision(
        "u-hitl",
        approved2["decision_id"],
        proposal=PROPOSAL,
        patch_text=patch_a,
        patch_paths=paths_b,
    )
    assert bad_paths["ok"] is False
    assert bad_paths["error"] == "paths_mismatch"

    # Pipeline : jeton pour A, exécution avec B
    approved3 = approve_decision(
        "u-hitl",
        PROPOSAL,
        human_channel=True,
        patch_text=patch_a,
        patch_paths=paths_a,
    )
    pipe = run_tool_pipeline(
        "u-hitl",
        PROPOSAL,
        decision_id=approved3["decision_id"],
        patch_text=patch_b,
        patch_paths=paths_b,
    )
    assert pipe["ok"] is False
    assert pipe.get("needs_hitl") is True


def test_export_after_wrong_binding_still_checks_forbidden():
    smuggle = export_patch_safe(
        ["tools/user/ok.py"],
        patch_text=(
            "copy from tools/user/ok.py\n"
            "copy to .github/workflows/x.yml\n"
        ),
        user_id="u-hitl",
    )
    assert smuggle["ok"] is False
