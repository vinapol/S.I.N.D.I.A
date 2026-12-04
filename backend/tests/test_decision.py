"""Couche E[U] — classement coups légaux sans LLM + DecideNext."""

from __future__ import annotations

from input.parse_guard import fast_path
from world.decision import (
    _score_codeur_row,
    decide_next,
    format_human_decision_message,
    notify_owner,
    propose_top_action,
    rank_moves,
)
from world.eu import expected_utility


def test_score_codeur_ready_beats_error():
    ready = _score_codeur_row(
        {
            "status": "ready",
            "updated_at": "2099-01-01T00:00:00+00:00",
            "title": "React fullstack API",
            "days": 5,
        }
    )
    err = _score_codeur_row({"status": "error", "title": "x"})
    assert ready > err


def test_collect_legal_moves_skips_soft(monkeypatch):
    import world.decision as dec

    monkeypatch.setattr(
        "world.slack_codeur.list_codeur_suivi",
        lambda **kw: {
            "ok": True,
            "data": [
                {
                    "id": "soft1",
                    "title": "IT sans lien",
                    "status": "soft",
                    "statut": "open",
                },
                {
                    "id": "ready1",
                    "title": "React Next",
                    "status": "ready",
                    "statut": "open",
                    "codeur_url": "https://www.codeur.com/projects/1-x",
                    "updated_at": "2099-01-01T00:00:00+00:00",
                },
            ],
        },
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
    # Couper mails / ops pour isoler le filtre soft
    monkeypatch.setattr(
        "world.ops.list_pending_ops",
        lambda *a, **k: {"ok": True, "data": []},
        raising=False,
    )

    moves = dec.collect_legal_moves("moise")
    codeur = [m for m in moves if m.get("kind") == "codeur"]
    assert len(codeur) == 1
    assert codeur[0]["id"] == "ready1"


def test_rank_moves_ok():
    out = rank_moves("moise", limit=3)
    assert out["ok"] is True
    assert "top" in out
    assert isinstance(out["top"], list)


def test_propose_top_action_no_crash(monkeypatch):
    monkeypatch.setattr(
        "world.decision.collect_legal_moves",
        lambda _uid: [
            {
                "kind": "codeur",
                "id": "1",
                "title": "Mission React",
                "score": 0.9,
                "eu": 180.0,
                "action": "ensure_world_plan",
                "goal": "Traiter offre Codeur : Mission React",
            }
        ],
    )

    def _fake_plan(uid, goal=None, **_):
        return {"ok": True, "deduplique": True, "data": {"id": "p1", "goal": goal}}

    monkeypatch.setattr("tools.notify.ensure_world_plan", _fake_plan)
    out = propose_top_action("moise", create_plan=True)
    assert out["ok"] is True
    assert out["chosen"]["title"] == "Mission React"
    assert "Priorité" in (out.get("summary") or "")


def test_fast_path_decide():
    hit = fast_path("décide")
    assert hit and hit[0] == "DECIDE_NEXT"
    hit2 = fast_path("que dois-tu faire")
    assert hit2 and hit2[0] == "DECIDE_NEXT"


def test_expected_utility_formula():
    d = expected_utility(p=0.8, utility=100.0, cost=20.0)
    assert d["eu"] == 76.0
    assert d["p"] == 0.8
    assert d["p_fail"] == 0.2


def test_human_message_readable():
    text = format_human_decision_message(
        kind="day_goal_inbox",
        title="3 opportunités dans le mandat",
        eu=90,
        detail={"p": 0.7},
        extra="Aperçu : Mission React.",
    )
    assert "Je viens de prioriser" in text
    assert "70 %" in text or "70%" in text
    assert "E[U]=" not in text
    assert "mail" not in text.casefold()


def test_notify_owner_goes_to_chat_not_mail(monkeypatch):
    import world.decision as dec

    monkeypatch.setattr(dec, "DECIDE_AUTO_MESSAGE", True)
    monkeypatch.setattr(dec, "DECIDE_CHAT_TOAST", False)
    monkeypatch.setattr(dec, "_latest_session_id", lambda _uid: "sess-1")
    turns = []

    def _append(sid, role, content, **kw):
        turns.append({"sid": sid, "role": role, "content": content})
        return turns

    monkeypatch.setattr("session.history.append_turn", _append)
    monkeypatch.setattr(
        "world.briefing.announce",
        lambda *a, **k: {"ok": True, "text": k.get("title") or a[1] if len(a) > 1 else ""},
    )
    out = notify_owner(
        "moise",
        title="Mission React",
        body="",
        eu=120.0,
        kind="codeur",
        goal="Traiter offre",
        detail={"p": 0.8, "utility": 200, "eu": 120},
    )
    assert out.get("chat", {}).get("ok") is True
    assert turns and turns[0]["role"] == "assistant"
    assert "Je viens de prioriser" in turns[0]["content"]
    assert "mail" not in out or out.get("mail") is None


def test_decide_next_executes_plan(monkeypatch, tmp_path):
    import world.decision as dec

    monkeypatch.setattr(dec, "_DATA", tmp_path)
    monkeypatch.setattr(dec, "_STATE_PATH", tmp_path / "decide_next.json")
    monkeypatch.setattr(dec, "DECIDE_ACTIVE", True)
    monkeypatch.setattr(dec, "DECIDE_COOLDOWN_S", 0)
    monkeypatch.setattr(dec, "DECIDE_AUTO_MESSAGE", False)
    monkeypatch.setattr(
        dec,
        "ensure_daily_pack",
        lambda _uid: {"ok": True, "deduplique": True, "ensured": True},
    )
    monkeypatch.setattr(
        dec,
        "collect_legal_moves",
        lambda _uid: [
            {
                "kind": "codeur",
                "id": "1",
                "title": "Mission React",
                "score": 0.95,
                "eu": 200.0,
                "eu_detail": {"p": 0.8, "utility": 250, "cost": 50, "eu": 200},
                "action": "ensure_world_plan",
                "goal": "Traiter offre Codeur : Mission React",
            }
        ],
    )
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda uid, goal=None, **_: {"ok": True, "goal": goal},
    )
    out = decide_next("moise", execute=True, force=True)
    assert out["ok"] is True
    assert out["chosen"]["kind"] == "codeur"
    assert (out.get("executed") or {}).get("mode") == "hitl_plan"
    assert "E[U]" in (out.get("reply") or "")


def test_pack_mail_plan_beats_day_goal_when_slots_pending(monkeypatch):
    """Slots mail pending → top-1 = plan pack mail (pas day_goal fixe)."""
    import world.decision as dec

    pack_goal = "Traiter les mails utiles en attente (triage HITL)"

    monkeypatch.setattr(
        dec,
        "pack_context",
        lambda _uid: {
            "goals": [pack_goal],
            "goals_cf": {pack_goal.casefold()},
            "ensured": True,
            "open": 1,
            "day": "2099-01-01",
            "checklist": [],
            "slots": {
                "mail.utile_pending": 4.0,
                "agenda.events_today": 0.0,
                "sindia.daily_objectives_open": 1.0,
                "codeur_actionable": 0,
            },
            "has_pack_work": True,
        },
    )
    monkeypatch.setattr(
        "world.slack_codeur.list_codeur_suivi",
        lambda **kw: {"ok": True, "data": []},
    )

    class _FakeConn:
        def execute(self, *a, **k):
            class _R:
                def fetchall(self_inner):
                    return [
                        {
                            "id": "plan-mail-pack",
                            "goal": pack_goal,
                            "created_at": "2099-01-01T00:00:00+00:00",
                            "updated_at": "2099-01-01T00:00:00+00:00",
                            "statut": "pending",
                        }
                    ]

                def fetchone(self_inner):
                    return None

            return _R()

        def close(self):
            return None

    monkeypatch.setattr("db.get_connection", lambda: _FakeConn())
    monkeypatch.setattr(
        "session.mail_triage.list_pending",
        lambda *a, **k: {"ok": True, "data": []},
    )
    monkeypatch.setattr(
        "world.ops.ops_enabled",
        lambda: False,
        raising=False,
    )
    monkeypatch.setattr(
        "world.day_goal.day_goal_status",
        lambda _uid: {
            "active": True,
            "opportunity_count": 2,
            "goal": {"id": "dg1", "goal": "mandat test", "stats": {"queries": 10}},
        },
    )
    monkeypatch.setattr(
        "exploration.engine.is_active",
        lambda: True,
    )
    monkeypatch.setattr(
        "world.day_goal.list_day_opportunities",
        lambda *a, **k: {"ok": True, "count": 2, "data": []},
    )

    moves = dec.collect_legal_moves("moise")
    assert moves, "attendu au moins un coup"
    top = moves[0]
    assert top.get("kind") == "plan"
    assert top.get("pack") is True
    assert "mails utiles" in str(top.get("goal") or "").casefold()
    day_goals = [m for m in moves if str(m.get("kind") or "").startswith("day_goal")]
    if day_goals:
        assert float(top.get("eu") or 0) > float(day_goals[0].get("eu") or 0)


def test_observe_includes_digital_and_pack(monkeypatch):
    import world.decision as dec

    monkeypatch.setattr(
        dec,
        "digital_snapshot",
        lambda _uid: {
            "mail.utile_pending": 3.0,
            "agenda.events_today": 1.0,
            "sindia.daily_objectives_open": 2.0,
            "codeur_actionable": 0,
        },
    )
    monkeypatch.setattr(
        "world.daily_objectives.status",
        lambda _uid: {
            "ok": True,
            "ensured": True,
            "ensured_day": "2099-01-01",
            "day": "2099-01-01",
            "open": 2,
            "goals": ["Traiter les mails utiles en attente (triage HITL)"],
            "self_improve": "x",
        },
    )
    monkeypatch.setattr(
        "world.daily_objectives.pack_goals_for",
        lambda *a, **k: ["Traiter les mails utiles en attente (triage HITL)"],
    )
    monkeypatch.setattr(dec, "rank_moves", lambda *a, **k: {"count": 0, "best": None})
    monkeypatch.setattr(
        "world.day_goal.day_goal_status",
        lambda _uid: {"active": False},
    )
    obs = dec.observe("moise")
    assert obs["digital"]["mail.utile_pending"] == 3.0
    assert obs["daily_pack"]["ensured"] is True
    assert obs["daily_pack"]["open"] == 2
