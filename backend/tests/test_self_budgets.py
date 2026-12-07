"""Budgets + audit append-only + scheduler sous plafond."""

from __future__ import annotations

import pytest

import self_improve.audit as audit
import self_improve.config as cfg
from self_improve.research import research_weakness
from self_improve.scheduler import run_background_cycle


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", "2")
    monkeypatch.setenv("SELF_IMPROVE_MAX_WEB_QUERIES", "3")
    monkeypatch.setenv("SELF_IMPROVE_MAX_IDE_MINUTES", "5")
    monkeypatch.setenv("SELF_IMPROVE_MAX_LLM_TOKENS", "1000")
    monkeypatch.setenv("SELF_IMPROVE_INTERVAL_S", "0")
    monkeypatch.setenv("SELF_IMPROVE_USER_ID", "bud")
    audit.set_backend("memory")
    audit.clear_memory()
    cfg.refresh()
    yield
    audit.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_config_budget_constants():
    assert cfg.SELF_IMPROVE_MAX_CYCLES_PER_DAY == 2
    assert cfg.SELF_IMPROVE_MAX_WEB_QUERIES == 3
    assert cfg.SELF_IMPROVE_MAX_IDE_MINUTES == 5
    assert cfg.SELF_IMPROVE_MAX_LLM_TOKENS == 1000


def test_audit_append_only_phases():
    for phase in ("hypothesis", "research", "experiment", "result", "hitl_decision"):
        out = audit.append_audit(phase, user_id="bud", payload={"n": phase})
        assert out["ok"] is True
    rows = audit.list_audit(user_id="bud")
    assert len(rows) == 5
    assert [r["phase"] for r in rows] == [
        "hypothesis", "research", "experiment", "result", "hitl_decision",
    ]


def test_budget_exceeded_refuses():
    ok = audit.consume_budget(web_queries=3)
    assert ok["ok"] is True
    refused = audit.check_budget(web_queries=1)
    assert refused["ok"] is False
    assert refused["error"] == "budget_exceeded"
    assert "web_queries" in refused["exceeded"]

    # research doit refuser quand budget web saturé
    out = research_weakness(
        "bud",
        {"module": "recall", "symptom": "x", "hypothesis": "y"},
        use_live_web=False,
    )
    assert out["ok"] is False
    assert out["error"] == "budget_exceeded"


def test_scheduler_default_off(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = run_background_cycle("bud")
    assert out["ran"] is False
    assert out["why"] == "self_improve_disabled"
    assert out["proposals"] == []


def test_scheduler_respects_cycle_budget():
    c1 = run_background_cycle("bud", max_research=0)
    assert c1["ok"] is True
    assert c1["ran"] is True
    c2 = run_background_cycle("bud", max_research=0)
    assert c2["ran"] is True
    c3 = run_background_cycle("bud", max_research=0)
    assert c3["ok"] is False
    assert c3["error"] == "budget_exceeded"


def test_budget_race_parallel_reserve():
    """Deux réserves concurrentes : une seule obtient le cycle."""
    import threading

    audit.clear_memory()
    # Remplir jusqu'à max-1 (plafond=2)
    assert audit.consume_budget(cycles=1)["ok"] is True

    results: list[dict] = []

    def _race():
        results.append(audit.reserve_cycle())

    t1 = threading.Thread(target=_race)
    t2 = threading.Thread(target=_race)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    oks = [r for r in results if r.get("ok")]
    fails = [r for r in results if not r.get("ok")]
    assert len(oks) == 1
    assert len(fails) == 1
    assert fails[0]["error"] in {"budget_exceeded", "cycle_in_progress"}
    audit.finish_cycle(refund=False)
