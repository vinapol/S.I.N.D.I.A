"""S3 — registre des faiblesses, détection, critique, API status."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import self_improve.config as cfg
import self_improve.telemetry as tel
import self_improve.weaknesses as weak
import world.action_stats as st
from self_improve.critic import critique


UID = "test-weak"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    tel.set_backend("memory")
    weak.set_backend("memory")
    tel.clear_memory()
    weak.clear_memory()
    st.set_stats_backend("memory")
    st.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_CRITIC_LLM", "0")
    cfg.refresh()
    yield
    tel.clear_memory()
    weak.clear_memory()
    st.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_crud_faiblesse():
    created = weak.create_faiblesse(
        UID,
        module="recall",
        symptom="oublis fréquents",
        evidence=[{"kind": "manual"}],
        frequency=3,
        impact=0.7,
    )
    assert created["ok"] is True
    fid = created["faiblesse"]["id"]
    listed = weak.list_faiblesses(UID)
    assert any(i["id"] == fid for i in listed["items"])
    upd = weak.update_faiblesse(UID, fid, statut="etudiee")
    assert upd["ok"] is True
    assert upd["faiblesse"]["statut"] == "etudiee"


def test_detect_from_action_stats():
    # plusieurs contradicted
    for _ in range(4):
        st.record_outcome(
            UID,
            "creer_note",
            {
                "real": True,
                "comparison": {"class": "contradicted", "surprise_bits": 1.0},
                "checks": [],
            },
            now=1_800_000_000.0,
        )
    out = weak.detect_from_action_stats(UID, min_n=2, contradicted_ratio=0.3)
    assert out["n"] >= 1
    assert any("contredit" in d["symptom"] for d in out["detected"])
    assert weak.list_faiblesses(UID)["items"]


def test_detect_from_trace_clusters():
    now = datetime.now(timezone.utc)
    for i in range(4):
        tel.record_trace(
            UID,
            "compare_outcome",
            module="executors",
            outcome_class="contradicted",
            observed_at=now,
        )
    out = weak.detect_from_traces(UID, min_cluster=3)
    assert out["n"] >= 1
    assert out["detected"][0]["module"] == "executors"


def test_critic_deterministic_missing_sources():
    out = critique(
        {"claims_sources": True, "sources": [], "summary": "selon la doc"},
        graph={"inconsistencies": [{"kind": "subset_contradiction"}]},
    )
    kinds = {f["kind"] for f in out["findings"]}
    assert "missing_sources" in kinds
    assert "inconsistency" in kinds
    assert out["deterministic_first"] is True
    assert out["llm_enabled"] is False


def test_kill_switch_blocks_create(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = weak.create_faiblesse(UID, module="x", symptom="y")
    assert out["ok"] is False


def test_api_status_and_weaknesses(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    weak.create_faiblesse(UID, module="decision", symptom="hésitations")
    from app.factory import create_app

    client = TestClient(create_app())
    r = client.get(f"/self/status?user_id={UID}")
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is True
    assert body["weaknesses"].get("ouverte", 0) >= 1

    r2 = client.get(f"/self/weaknesses?user_id={UID}")
    assert r2.status_code == 200
    assert len(r2.json()["items"]) >= 1
