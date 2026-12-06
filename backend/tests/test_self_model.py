"""S2 — self-model inventaire + candidates causales pending."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import self_improve.config as cfg
import self_improve.self_model as sm
import self_improve.telemetry as tel


UID = "test-self-model"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    tel.set_backend("memory")
    tel.clear_memory()
    sm.clear_pending_updates()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    yield
    tel.clear_memory()
    sm.clear_pending_updates()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_static_inventory_entities():
    ents = sm.module_entities()
    ids = {e["args"][0] for e in ents}
    assert "prediction" in ids
    assert "decision" in ids
    assert "EXPLORE_WEB" in ids
    assert "LLM" in ids
    assert "IDE" in ids
    for e in ents:
        assert e["domain"] == "self"
        assert e["observation_only"] is True


def test_self_model_graph_has_hitl_flag():
    g = sm.self_model_graph(scan=False)
    assert g["hitl_required"] is True
    assert len(g["entities"]) >= 8


def test_propose_causal_from_traces_pending_only():
    now = datetime.now(timezone.utc)
    for i in range(3):
        tel.record_trace(
            UID,
            "step",
            module="recall",
            outcome_class="timeout",
            observed_at=now + timedelta(seconds=i),
        )
        tel.record_trace(
            UID,
            "step",
            module="decision",
            outcome_class="partial",
            observed_at=now + timedelta(seconds=i + 0.5),
        )
    out = sm.propose_causal_from_traces(UID, min_support=2)
    assert out["ok"] is True
    assert out["pending_only"] is True
    assert out["n_pending"] >= 1
    for p in out["proposees"]:
        assert p["statut"] == "pending"
        assert p["source"] == "self_traces"


def test_kill_switch_blocks_causal(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = sm.propose_causal_from_traces(UID)
    assert out.get("proposees") == []
    assert out.get("why") == "self_improve_disabled"
