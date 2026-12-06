"""S1 — self-telemetry (kill switch, sanitization, instrument_step)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

import self_improve.config as cfg
import self_improve.telemetry as tel
from world.compare_outcome import compare


UID = "test-self-tel"


@pytest.fixture(autouse=True)
def _env_and_memory(monkeypatch):
    tel.set_backend("memory")
    tel.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    yield
    tel.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_kill_switch_noop(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = tel.record_trace(UID, "decision", module="decision", outcome_class="ok")
    assert out["recorded"] is False
    assert tel.list_traces(UID) == []


def test_record_trace_and_atom(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    out = tel.record_trace(
        UID,
        "compare_outcome",
        latency_ms=12.5,
        outcome_class="partial",
        module="compare_outcome",
        summary={"action": "creer_note", "text": "SECRET RAW CONVERSATION"},
    )
    assert out["recorded"] is True
    atom = out["atom"]
    assert atom["domain"] == "self"
    assert atom["source"] == "telemetry"
    assert atom["observation_only"] is True
    rows = tel.list_traces(UID)
    assert len(rows) == 1
    assert "text" not in rows[0]["summary"]
    assert rows[0]["summary"].get("action") == "creer_note"


def test_instrument_step(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    with tel.instrument_step(UID, "decision_tick", module="decision") as st:
        st["outcome_class"] = "confirmed"
        st["summary"]["n"] = 1
    assert st["latency_ms"] >= 0
    assert st["recorded"]["recorded"] is True
    assert len(tel.list_traces(UID)) == 1


def test_purge_expired(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    past = datetime.now(timezone.utc) - timedelta(days=40)
    tel.record_trace(
        UID, "old", module="x", observed_at=past, ttl_days=1, outcome_class="ok"
    )
    tel.record_trace(UID, "new", module="x", outcome_class="ok")
    purged = tel.purge_expired()
    assert purged["purged"] >= 1
    steps = {r["step"] for r in tel.list_traces(UID)}
    assert "new" in steps
    assert "old" not in steps


def test_compare_wires_telemetry(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    out = compare(
        {"p_success": 0.8},
        [{"ok": True, "verdict": "confirmed", "conf": 0.8}],
        user_id=UID,
        action="creer_note",
        dt_s=0.05,
    )
    assert out["class"] == "confirmed"
    rows = tel.list_traces(UID)
    assert len(rows) == 1
    assert rows[0]["outcome_class"] == "confirmed"
    assert rows[0]["module"] == "compare_outcome"
