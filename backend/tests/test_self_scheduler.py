"""Scheduler self-improve : double flag, 1 cycle/jour, arrêt propre."""

from __future__ import annotations

import time

import pytest

import self_improve.audit as audit
import self_improve.config as cfg
import self_improve.proposals as proposals
import self_improve.scheduler as sched
import self_improve.weaknesses as weak


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    audit.set_backend("memory")
    audit.clear_memory()
    proposals.set_backend("memory")
    proposals.clear_memory()
    weak.set_backend("memory")
    weak.clear_memory()
    sched.stop_scheduler()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "0")
    monkeypatch.setenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", "1")
    monkeypatch.setenv("SELF_IMPROVE_INTERVAL_S", "0")
    monkeypatch.setenv("SELF_IMPROVE_USER_ID", "sched-u")
    cfg.refresh()
    yield
    sched.stop_scheduler()
    audit.clear_memory()
    proposals.clear_memory()
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "0")
    cfg.refresh()


def test_no_thread_when_enabled_off(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "1")
    cfg.refresh()
    assert sched.start_scheduler() is False
    assert sched.scheduler_running() is False


def test_no_thread_when_scheduler_off(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "0")
    cfg.refresh()
    assert sched.start_scheduler() is False
    assert sched.scheduler_running() is False


def test_starts_and_stops_cleanly(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "1")
    monkeypatch.setenv("SELF_IMPROVE_INTERVAL_S", "3600")
    cfg.refresh()
    assert sched.start_scheduler() is True
    assert sched.scheduler_running() is True
    # Idempotent
    assert sched.start_scheduler() is True
    sched.stop_scheduler()
    time.sleep(0.05)
    assert sched.scheduler_running() is False


def test_at_most_one_cycle_per_day_manual_and_budget(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", "1")
    cfg.refresh()
    c1 = sched.run_background_cycle("sched-u", max_research=0, persist_proposals=True)
    assert c1["ok"] is True
    assert c1["ran"] is True
    c2 = sched.run_background_cycle("sched-u", max_research=0)
    assert c2["ran"] is False
    assert c2["error"] == "budget_exceeded"
    assert "cycles" in (c2.get("exceeded") or [])


def test_default_budget_is_one_cycle(monkeypatch):
    monkeypatch.delenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", raising=False)
    cfg.refresh()
    assert cfg.max_cycles_per_day() == 1
    assert audit.budget_limits()["cycles"] == 1.0


def test_cycle_persists_proposals(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", "1")
    cfg.refresh()
    weak.create_faiblesse(
        "sched-u",
        module="recall",
        symptom="oublis",
        evidence=[{"kind": "test"}],
    )
    out = sched.run_background_cycle("sched-u", max_research=1)
    assert out["ran"] is True
    listed = proposals.list_proposals("sched-u")
    assert listed["ok"] is True
    # research peut produire 0 ou 1 selon budget web — au moins le cycle a tourné
    assert "stored" in out
