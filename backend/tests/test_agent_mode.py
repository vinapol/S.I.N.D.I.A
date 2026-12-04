"""Mode agent borné — scopes + allowlist + auto-accept."""

from __future__ import annotations

import world.agent_mode as am
from input.parse_guard import fast_path


def test_plan_steps_auto_ok_codeur():
    ok, types = am.plan_steps_auto_ok(
        [
            {"action": {"type": "codeur_suivi_list"}},
            {"action": {"type": "open_panel", "panel": "suivi_codeur"}},
        ]
    )
    assert ok is True
    assert "codeur_suivi_list" in types


def test_plan_steps_reject_mail_send():
    ok, types = am.plan_steps_auto_ok(
        [{"action": {"type": "mail_send"}}]
    )
    assert ok is False
    assert "mail_send" in types


def test_scope_for_codeur_move():
    assert am.scope_for_move({"kind": "codeur", "goal": "x"}) == "codeur"
    assert am.scope_for_goal("Suivre le pipeline Slack→Codeur") == "codeur"
    assert am.scope_for_goal("Traiter les mails utiles en attente") == "mail"


def test_enable_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(am, "ACTIVE", False)
    monkeypatch.setattr(am, "_STATE_PATH", tmp_path / "agent.json")
    assert am.is_active("moise") is False
    out = am.enable("moise", on=True, scopes=["codeur", "mail"])
    assert out["active"] is True
    assert set(out["scopes"]) == {"codeur", "mail"}
    am.enable("moise", on=False)
    assert am.is_active("moise") is False


def test_try_auto_execute_out_of_scope(tmp_path, monkeypatch):
    monkeypatch.setattr(am, "ACTIVE", True)
    monkeypatch.setattr(am, "_STATE_PATH", tmp_path / "agent2.json")
    monkeypatch.setattr(am, "SCOPES_RAW", "codeur")
    out = am.try_auto_execute_plan(
        "moise",
        {"data": {"id": "p1"}},
        {"kind": "mail_utile", "goal": "Traiter mail utile : x"},
    )
    assert out.get("skipped") is True
    assert out.get("reason") == "out_of_scope"


def test_try_auto_execute_accepts(tmp_path, monkeypatch):
    monkeypatch.setattr(am, "ACTIVE", True)
    monkeypatch.setattr(am, "_STATE_PATH", tmp_path / "agent3.json")
    monkeypatch.setattr(am, "SCOPES_RAW", "codeur")
    monkeypatch.setattr(am, "MAX_PER_HOUR", 10)
    monkeypatch.setattr(am, "NOTIFY", False)
    monkeypatch.setattr(
        am,
        "_load_plan_steps",
        lambda uid, pid: [
            {"action": {"type": "codeur_suivi_list"}},
            {"action": {"type": "open_panel"}},
        ],
    )
    called = {}

    def fake_decide(uid, pid, accept):
        called["uid"] = uid
        called["pid"] = pid
        called["accept"] = accept
        return {"ok": True, "data": {"id": pid, "statut": "executed"}}

    monkeypatch.setattr("world.plan.decide_plan", fake_decide)
    out = am.try_auto_execute_plan(
        "moise",
        {"data": {"id": "plan-codeur-1"}},
        {
            "kind": "codeur",
            "goal": "Traiter offre Codeur : React",
            "eu": 50,
        },
    )
    assert out.get("auto_accepted") is True
    assert called["accept"] is True
    assert called["pid"] == "plan-codeur-1"


def test_execute_move_agent_plan(monkeypatch, tmp_path):
    import world.decision as dec

    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda uid, goal=None, **_: {"ok": True, "data": {"id": "p-agent"}},
    )
    monkeypatch.setattr(
        "world.agent_mode.try_auto_execute_plan",
        lambda uid, plan, move: {
            "ok": True,
            "auto_accepted": True,
            "plan_id": "p-agent",
            "scope": "codeur",
        },
    )
    out = dec._execute_move(
        "moise",
        {
            "action": "ensure_world_plan",
            "kind": "codeur",
            "goal": "Traiter offre Codeur : X",
            "title": "Offre",
            "eu": 10,
        },
    )
    assert out["mode"] == "agent_plan"


def test_fast_path_agent():
    hit = fast_path("active le mode agent")
    assert hit and hit[0] == "AGENT_ENABLE"
    assert hit[1].get("on") is True
    hit2 = fast_path("statut du mode agent")
    assert hit2 and hit2[0] == "AGENT_STATUS"
    hit3 = fast_path("fais un tour agent")
    assert hit3 and hit3[0] == "AGENT_TICK"
    hit4 = fast_path("coupe le mode agent")
    assert hit4 and hit4[0] == "AGENT_ENABLE"
    assert hit4[1].get("on") is False


def test_agent_tick_seeds_day_if_not_ensured(tmp_path, monkeypatch):
    """agent_tick appelle ensure_daily_pack avant rank / decide."""
    monkeypatch.setattr(am, "ACTIVE", True)
    monkeypatch.setattr(am, "_STATE_PATH", tmp_path / "agent_seed.json")
    monkeypatch.setattr(am, "NOTIFY", False)

    ensure_calls: list[str] = []

    def fake_ensure(uid):
        ensure_calls.append(uid)
        return {
            "ok": True,
            "day": "2099-01-01",
            "deduplique": False,
            "ensured": True,
            "goals": ["Traiter les mails utiles en attente (triage HITL)"],
        }

    monkeypatch.setattr("world.decision.ensure_daily_pack", fake_ensure)
    monkeypatch.setattr(
        "world.decision.rank_moves",
        lambda *a, **k: {"ok": True, "top": [], "best": None, "count": 0},
    )
    monkeypatch.setattr(
        "world.decision.decide_next",
        lambda *a, **k: {
            "ok": True,
            "chosen": None,
            "reply": "idle",
            "executed": None,
        },
    )
    monkeypatch.setattr(am, "drain_pending", lambda *a, **k: {"ok": True, "n": 0, "drained": []})

    out = am.agent_tick("moise", force=True, execute=False, drain=False)
    assert out["ok"] is True
    assert ensure_calls == ["moise"]
    assert out.get("pack_ensure", {}).get("ok") is True
    assert out["pack_ensure"].get("deduplique") is False
