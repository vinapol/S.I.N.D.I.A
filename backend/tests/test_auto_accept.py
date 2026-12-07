"""Phase 13 — HITL progressif (auto-accept)."""

from __future__ import annotations

import importlib

import memory.auto_accept as aa


def test_default_no_auto_accept(monkeypatch):
    """Sans HITL_AUTO_ACCEPT : pas d'auto-accept (défaut 0)."""
    monkeypatch.delenv("HITL_AUTO_ACCEPT", raising=False)
    mod = importlib.reload(aa)
    try:
        assert mod.ACTIVE is False
        assert not mod.eligible_relation(
            {"support": 99, "source": "user"}, source_confiance=1.0
        )
        assert mod.status()["active"] is False
    finally:
        importlib.reload(aa)


def test_support_from_source_generalize():
    assert aa.support_from_source("consolidation:generalize:5") == 5
    assert aa.support_from_source("user", 2) == 2
    assert aa.support_from_source("web:https://x", 1) == 1


def test_eligible_relation_thresholds(monkeypatch):
    monkeypatch.setattr(aa, "ACTIVE", True)
    monkeypatch.setattr(aa, "MIN_SUPPORT", 3)
    monkeypatch.setattr(aa, "MIN_SOURCE", 0.85)

    assert not aa.eligible_relation({"support": 2, "source": "user"}, source_confiance=1.0)
    assert aa.eligible_relation({"support": 3, "source": "user"}, source_confiance=0.9)
    assert not aa.eligible_relation(
        {"support": 5, "source": "web:x"}, source_confiance=0.5
    )
    assert not aa.eligible_relation(
        {"support": 5, "source": "user", "ever_rejected": True},
        source_confiance=1.0,
    )
    assert not aa.eligible_relation(
        {"support": 9, "source": "web:veille:https://x"},
        source_confiance=1.0,
    )


def test_eligible_relation_kill_switch(monkeypatch):
    monkeypatch.setattr(aa, "ACTIVE", False)
    assert not aa.eligible_relation({"support": 99}, source_confiance=1.0)


def test_eligible_causal(monkeypatch):
    monkeypatch.setattr(aa, "ACTIVE", True)
    monkeypatch.setattr(aa, "CAUSAL_MIN_OCC", 5)
    monkeypatch.setattr(aa, "CAUSAL_MIN_TAUX", 0.85)

    assert not aa.eligible_causal({"occurrences": 4, "taux": 1.0})
    assert not aa.eligible_causal({"occurrences": 6, "taux": 0.7})
    assert aa.eligible_causal({"occurrences": 5, "taux": 0.85})
    assert not aa.eligible_causal(
        {"occurrences": 9, "taux": 1.0, "ever_rejected": True}
    )


def test_status_shape():
    st = aa.status()
    assert st["ok"] is True
    assert "active" in st
    assert "min_support" in st


def test_propose_bumps_support_sql():
    """Le SQL d'upsert incrémente support (pas DO NOTHING)."""
    from memory import relations_candidates as rc

    class FakeConn:
        def __init__(self):
            self.queries = []

        def execute(self, q, params=None):
            self.queries.append((q, params))

            class R:
                def fetchone(self_inner):
                    return {"id": "c1", "support": 2}

            return R()

    conn = FakeConn()
    out = rc.propose_candidates(
        conn, "moise", "f1", "les dauphins sont des mammiferes", "user"
    )
    assert len(out) == 1
    sql = conn.queries[0][0]
    assert "support" in sql
    assert "DO UPDATE" in sql
    assert out[0]["support"] == 2
