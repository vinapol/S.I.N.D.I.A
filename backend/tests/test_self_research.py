"""S5 — self-research : queries, wrap untrusted, HITL, jamais haute confiance."""

from __future__ import annotations

import pytest

import self_improve.config as cfg
from self_improve.research import generate_queries, research_weakness


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    yield
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


FAIBLESSE = {
    "id": "fw-1",
    "module": "recall",
    "symptom": "oublis après timeout Qdrant",
    "hypothesis": "top-k trop bas / index froid",
}


def test_generate_queries_capped():
    qs = generate_queries(FAIBLESSE)
    assert 1 <= len(qs) <= cfg.max_queries_per_weakness()
    assert any("recall" in q.lower() or "failure" in q.lower() for q in qs)
    # Pas de fuite du symptôme libre dans les requêtes
    blob = " ".join(qs).lower()
    assert "oublis après timeout" not in blob
    assert "top-k trop bas" not in blob


def test_research_proposal_hitl_and_untrusted():
    out = research_weakness("test-research", FAIBLESSE, use_live_web=False)
    assert out["ok"] is True
    assert out["needs_hitl"] is True
    assert out["hitl"]["needs_hitl"] is True
    prop = out["proposal"]
    assert prop["candidate_lib"]["name"]
    assert prop["candidate_lib"]["version"]
    assert prop["candidate_lib"]["license"]
    assert prop["eval_protocol"]
    assert prop["expected_gain"]
    assert prop["web_never_high_trust"] is True
    for src in prop["sources_wrapped"]:
        assert src.get("high_trust_fact") is False
        assert src.get("trust") == "low"
        wrapped = src.get("content_wrapped") or ""
        assert "donnees_non_fiables" in wrapped


def test_research_disabled(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = research_weakness("test-research", FAIBLESSE)
    assert out["ok"] is False
