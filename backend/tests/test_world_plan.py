"""Phase 15 — planification courte HITL."""

from __future__ import annotations

from uuid import uuid4

from input.parse_guard import fast_path
from world import plan as wp


def test_detect_scenario():
    assert wp.detect_scenario("stabiliser le cpu") == "organisation"
    assert wp.detect_scenario("apprendre le code python") == "code"
    assert wp.detect_scenario("organiser ma semaine") == "organisation"
    assert wp.detect_scenario("rédiger un mail de relance") == "mail"
    assert wp.detect_scenario("relancer les prospects froids") == "prospection"


def test_is_plan_utterance_and_fast_path():
    assert wp.is_plan_utterance("prépare un plan pour baisser le cpu")
    i, p = fast_path("prépare un plan pour stabiliser la machine")
    assert i == "PLANIFY"
    assert "stabiliser" in (p.get("goal") or "").casefold()


def test_build_code_steps():
    steps, sim = wp.build_steps("moise", "apprendre structures", "code")
    assert sim is None
    assert 1 <= len(steps) <= 2
    assert steps[0]["kind"] == "explore_sujet"


def test_propose_and_decide_plan():
    uid = f"plan-test-{uuid4().hex[:8]}"
    res = wp.propose_plan(uid, "explorer le code texte")
    assert res["ok"] is True
    pid = res["data"]["id"]
    assert res["data"]["statut"] == "pending"
    assert res["data"]["scenario"] in {"code", "organisation"}

    listed = wp.list_plans(uid, statut="pending")
    assert any(p["id"] == pid for p in listed.get("data") or [])

    dec = wp.decide_plan(uid, pid, accept=True)
    assert dec["ok"] is True
    assert dec["data"]["statut"] == "accepted"

    # cleanup
    from db import get_connection

    conn = get_connection()
    try:
        conn.execute("DELETE FROM world_plans WHERE user_id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()


def test_format_plan_reply():
    text = wp.format_plan_reply(
        {
            "ok": True,
            "data": {
                "goal": "x",
                "scenario": "code",
                "steps": [{"label": "pas 1"}],
            },
        }
    )
    assert "Plan proposé" in text
    assert "pas 1" in text
