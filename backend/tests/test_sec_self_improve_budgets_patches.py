"""Correctifs Avant self-improve : M2, M3, M11/F31 (déjà verts), M12."""

from __future__ import annotations

from pathlib import Path

import pytest

from self_improve import interventions as iv
from world.tool_request import _sanitize_context


def test_m2_pending_gitignored():
    root = Path(__file__).resolve().parents[2]
    gi = (root / ".gitignore").read_text(encoding="utf-8")
    assert "tool_requests/PENDING.md" in gi


def test_m2_context_sanitized_no_evidence_or_userid():
    cleaned = _sanitize_context(
        {
            "source": "self_lexicon_gap",
            "evidence": [{"url": "https://evil.example", "snippet": "secret"}],
            "user_id": "moise",
            "gap_kind": "missing_capability",
            "value": "cpu_temp",
            "cursor_pr_note": "drop me",
        }
    )
    assert "evidence" not in cleaned
    assert "user_id" not in cleaned
    assert "cursor_pr_note" not in cleaned
    assert cleaned["gap_kind"] == "missing_capability"
    assert cleaned["value"] == "cpu_temp"


def test_m12_fake_metrics_outside_tests_refused(monkeypatch):
    monkeypatch.setattr(iv, "_testing_context", lambda: False)
    monkeypatch.setattr(iv, "_ide_enabled", lambda: False)
    monkeypatch.setattr(iv, "is_enabled", lambda: True)
    out = iv.run_intervention(
        "u1",
        {"kind": "module_off", "prediction": {"expected_delta": 0.1}},
        fake_metrics={"score": 0.99},
    )
    assert out.get("ok") is False
    assert out.get("error") == "fake_metrics_forbidden"


def test_m12_no_synthetic_score_outside_tests(monkeypatch):
    monkeypatch.setattr(iv, "_testing_context", lambda: False)
    monkeypatch.setattr(iv, "_ide_enabled", lambda: False)
    monkeypatch.setattr(iv, "is_enabled", lambda: True)
    out = iv.run_intervention(
        "u1",
        {"kind": "module_off", "prediction": {"expected_delta": 0.5}},
    )
    assert out.get("ok") is False
    assert out.get("error") == "ide_required_for_intervention"


def test_m3_consume_before_web(monkeypatch):
    """research réserve le budget avant tout appel web."""
    from self_improve import research as rs

    order: list[str] = []

    def fake_consume(**kwargs):
        order.append("consume")
        return {"ok": True, "usage": {}}

    def fake_web(*args, **kwargs):
        order.append("web")
        return [{"title": "t", "url": "https://example.com", "snippet": "x"}]

    monkeypatch.setattr(rs, "is_enabled", lambda: True)
    monkeypatch.setattr(rs, "consume_budget", fake_consume)
    monkeypatch.setattr(rs, "_call_web_explore", fake_web)
    monkeypatch.setattr(rs, "generate_queries", lambda f: ["q1"])
    monkeypatch.setattr(rs, "max_pages_per_weakness", lambda: 2)
    monkeypatch.setattr(rs, "append_audit", lambda *a, **k: None)

    out = rs.research_weakness(
        "u1",
        {"id": "w1", "module": "memory", "error_class": "x"},
        use_live_web=True,
    )
    assert order[0] == "consume"
    assert "web" in order
    assert isinstance(out, dict)
