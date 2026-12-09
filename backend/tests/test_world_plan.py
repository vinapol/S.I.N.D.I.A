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


def test_extract_sujet_ignores_a_partir_de():
    """Locutions figées → pas de sujet « partir » ; document joint prioritaire."""
    phrase = (
        "à partir du document « prospects_freelance » "
        "(id=98ca7f23-a86b-4603-a3e4-198d4a1523d6) fichier prospects_freelance.xlsx : "
        "dans ce fichier extrait les startup top priorité et note les dan un .md"
    )
    sujet = wp.extract_sujet_from_goal(phrase)
    assert sujet == "prospects_freelance"
    assert sujet.casefold() != "partir"

    steps, _ = wp.build_steps("moise", phrase, "code")
    assert steps[0]["kind"] == "explore_sujet"
    assert steps[0]["action"]["sujets"] == ["prospects_freelance"]
    assert "partir" not in (steps[0].get("label") or "").casefold()

    assert wp.extract_sujet_from_goal("apprendre le code au lieu de rust") != "lieu"
    assert "partir" not in wp.extract_sujet_from_goal(
        "à partir de ce fichier analyse le graphe"
    ).casefold()


def test_build_daily_goal_steps_executable():
    triage, _ = wp.build_steps(
        "moise", "Traiter les mails utiles en attente (triage HITL)", "organisation"
    )
    assert triage[0]["action"]["type"] == "mail_triage_run"
    codeur, _ = wp.build_steps(
        "moise",
        "Suivre le pipeline Slack→Codeur (pitches prêts / HITL)",
        "prospection",
    )
    assert codeur[0]["action"]["type"] == "codeur_suivi_list"
    rel, _ = wp.build_steps(
        "moise",
        "Valider les relation_candidates pending (dont veille)",
        "organisation",
    )
    assert rel[0]["action"]["type"] == "relations_pending_count"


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
    assert dec["data"]["statut"] in {"accepted", "executed"}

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


def test_plan_infeasible_mars_refuse(monkeypatch):
    queued = {"n": 0}
    inserted = {"n": 0}

    def _no_queue(*_a, **_k):
        queued["n"] += 1
        return {"queued": True, "proposal": {"id": "should-not"}}

    class _BoomConn:
        def execute(self, *_a, **_k):
            inserted["n"] += 1
            raise AssertionError("INSERT world_plans ne doit pas être appelé")

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", _no_queue)
    monkeypatch.setattr(wp, "get_connection", lambda: _BoomConn())

    res = wp.propose_plan("moise", "un voyage sur Mars demain")
    assert res["ok"] is False
    assert res.get("infeasible") is True
    assert queued["n"] == 0
    assert inserted["n"] == 0
    reply = wp.format_plan_reply(res)
    assert "Je ne peux pas planifier ça" in reply
    assert res.get("alternative")


def test_plan_voyage_lyon_ok(monkeypatch):
    from world.plan_feasibility import assess_feasibility

    assert assess_feasibility("un voyage à Lyon demain")["feasible"] is True

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", lambda *_a, **_k: None)
    monkeypatch.setattr(
        wp,
        "build_steps",
        lambda *_a, **_k: ([{"kind": "note", "label": "réserver"}], None),
    )

    class _FakeConn:
        def execute(self, *_a, **_k):
            class _R:
                def fetchone(self_inner):
                    return {"id": "11111111-1111-1111-1111-111111111111", "created_at": "t"}

            return _R()

        def commit(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(wp, "get_connection", lambda: _FakeConn())
    res = wp.propose_plan("moise", "un voyage à Lyon demain")
    assert res["ok"] is True
    assert not res.get("infeasible")


def test_plan_rust_3_mois_ok():
    from world.plan_feasibility import assess_feasibility

    feas = assess_feasibility("apprendre Rust en 3 mois")
    assert feas["feasible"] is True
