"""Phase F — ``planning_priority`` influence le classement DecideNext / plan."""

from __future__ import annotations

import pytest

import world.action_stats as st
from world.decision import apply_planning_priority, resolve_action_type

T0 = 1_800_000_000.0
UID = "test-priority-decision"


@pytest.fixture(autouse=True)
def _memory():
    st.set_stats_backend("memory")
    st.clear_memory()
    yield
    st.clear_memory()


def _outcome(klass, *, real=True):
    return {
        "real": real,
        "status": "success",
        "checks": [],
        "comparison": {"class": klass, "surprise_bits": 0.1},
    }


def test_resolve_action_type_from_goal():
    assert resolve_action_type({"goal": "créer une note demo : hello"}) == "creer_note"
    assert resolve_action_type({"kind": "mail_utile", "goal": ""}) == "classer_mails"
    assert resolve_action_type({"action_type": "archiver_mails"}) == "archiver_mails"
    # Sans but mappable ni kind mail → None
    assert resolve_action_type({"kind": "codeur", "goal": ""}) is None
    assert resolve_action_type({"kind": "day_goal_seed", "title": "x"}) is None


def test_apply_planning_priority_deprioritizes_rejected_action():
    # Même score / E[U] de départ ; un historique de refus baisse creer_note.
    for _ in range(4):
        st.record_decision(UID, "creer_note", accepted=False, now=T0)
    for _ in range(4):
        st.record_outcome(UID, "creer_note", _outcome("confirmed"), now=T0)

    moves = [
        {
            "kind": "plan",
            "id": "good",
            "title": "Archiver",
            "score": 0.8,
            "eu": 100.0,
            "goal": "archiver les mails promo",
            "action": "ensure_world_plan",
        },
        {
            "kind": "plan",
            "id": "bad",
            "title": "Note refusée",
            "score": 0.8,
            "eu": 100.0,
            "goal": "créer une note demo : x",
            "action": "ensure_world_plan",
        },
    ]
    ranked = apply_planning_priority(UID, moves, now=T0)
    assert ranked[0]["id"] == "good"
    assert ranked[1]["id"] == "bad"
    bad = ranked[1]
    assert bad["action_type"] == "creer_note"
    assert bad["planning_priority"]["has_data"] is True
    assert bad["priority_factor"] < 1.0
    assert bad["score"] < 0.8
    assert bad["eu"] < 100.0


def test_no_stats_leaves_relative_order():
    moves = [
        {"id": "a", "score": 0.9, "eu": 50.0, "goal": "créer une note a : x"},
        {"id": "b", "score": 0.7, "eu": 40.0, "goal": "créer une note b : y"},
    ]
    ranked = apply_planning_priority(UID, moves, now=T0)
    assert [m["id"] for m in ranked] == ["a", "b"]
    assert "priority_factor" not in ranked[0]
    assert ranked[0]["planning_priority"]["has_data"] is False


def test_planning_priority_floor():
    # Beaucoup de refus → score bas mais plancher 0.25
    for _ in range(20):
        st.record_decision(UID, "creer_note", accepted=False, now=T0)
    moves = [
        {
            "id": "x",
            "score": 1.0,
            "eu": 100.0,
            "goal": "créer une note floor : x",
            "action": "ensure_world_plan",
        }
    ]
    ranked = apply_planning_priority(UID, moves, now=T0)
    assert ranked[0]["priority_factor"] >= 0.25
    assert ranked[0]["score"] >= 0.25


def test_collect_legal_moves_attaches_priority(monkeypatch):
    import world.decision as dec

    st.record_decision(UID, "classer_mails", accepted=False, now=T0)
    st.record_decision(UID, "classer_mails", accepted=False, now=T0)

    monkeypatch.setattr(
        "world.slack_codeur.list_codeur_suivi",
        lambda **kw: {"ok": True, "data": []},
    )

    class _FakeConn:
        def execute(self, *a, **k):
            class _R:
                def fetchall(self_inner):
                    return []

                def fetchone(self_inner):
                    return None

            return _R()

        def close(self):
            return None

    monkeypatch.setattr("db.get_connection", lambda: _FakeConn())
    monkeypatch.setattr(
        "session.mail_triage.list_pending",
        lambda *a, **k: {
            "ok": True,
            "data": [
                {
                    "id": "m1",
                    "subject": "Devis mission",
                    "kind": "utile",
                    "date": "2099-01-01T00:00:00+00:00",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "world.ops.ops_enabled",
        lambda: False,
        raising=False,
    )
    monkeypatch.setattr(
        "world.day_goal.day_goal_status",
        lambda *a, **k: {"active": False},
        raising=False,
    )
    monkeypatch.setattr(
        dec,
        "pack_context",
        lambda uid: {
            "goals": [],
            "goals_cf": set(),
            "ensured": True,
            "open": 0,
            "day": None,
            "checklist": [],
            "slots": {},
            "has_pack_work": False,
        },
    )

    moves = dec.collect_legal_moves(UID)
    mail = [m for m in moves if m.get("kind") == "mail_utile"]
    assert mail
    assert mail[0].get("action_type") == "classer_mails"
    assert "planning_priority" in mail[0]
