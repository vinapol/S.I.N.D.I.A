"""Objectifs quotidiens mixtes — idempotence, rotation, dédup plans."""

from __future__ import annotations

from datetime import date

import world.daily_objectives as daily


def test_self_improve_rotation():
    g0 = daily.self_improve_goal_for("2026-01-01")  # ordinal
    g1 = daily.self_improve_goal_for("2026-01-02")
    g2 = daily.self_improve_goal_for("2026-01-03")
    g3 = daily.self_improve_goal_for("2026-01-04")
    assert {g0, g1, g2} == set(daily.SELF_IMPROVE_GOALS)
    assert g3 == g0  # cycle 3


def test_pack_includes_business_and_self(monkeypatch):
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", True)
    goals = daily.pack_goals_for(date.today().isoformat())
    assert daily.BUSINESS_GOALS[0] in goals
    assert daily.VEILLE_REVIEW_GOAL in goals
    assert any(g in daily.SELF_IMPROVE_GOALS for g in goals)
    assert len(goals) == len(daily.BUSINESS_GOALS) + 2


def test_ensure_idempotent(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", False)
    monkeypatch.setattr(daily, "SIGNAL_GATE", False)  # ancien comportement
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily.json")
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: {"ok": True, "skipped": True},
    )
    monkeypatch.setattr(
        "world.simulate.simulate_digital",
        lambda *a, **k: {
            "ok": True,
            "timeline": [{"t": 0, "kind": "contrefactuel"}],
            "event_rules": {"n_fired": 0},
        },
    )

    calls = []

    def fake_plan(uid, goal="", **kw):
        calls.append(goal)
        return {"ok": True, "data": {"id": f"p-{len(calls)}"}}

    monkeypatch.setattr("tools.notify.ensure_world_plan", fake_plan)
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 0)

    out1 = daily.ensure_daily_objectives("moise")
    assert out1["ok"] is True
    assert out1.get("deduplique") is not True
    assert out1.get("counterfactual", {}).get("ok") is True
    n = len(calls)

    out2 = daily.ensure_daily_objectives("moise")
    assert out2.get("deduplique") is True
    assert len(calls) == n  # pas de nouveaux plans

    out3 = daily.ensure_daily_objectives("moise", force=True)
    assert out3.get("deduplique") is not True
    assert len(calls) == n * 2


def test_signal_gate_skips_empty_work(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", False)
    monkeypatch.setattr(daily, "SIGNAL_GATE", True)
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily_gate.json")
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: {"ok": True, "hitl": k.get("hitl_created")},
    )
    monkeypatch.setattr(
        "world.simulate.simulate_digital",
        lambda *a, **k: {"ok": True, "timeline": [], "event_rules": {"n_fired": 0}},
    )
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 0)
    monkeypatch.setattr(
        daily,
        "goal_signal",
        lambda goal, uid: {"need": False, "signal": 0, "kind": "none"},
    )
    calls = []
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda *a, **k: calls.append(k) or {"ok": True, "data": {"id": "x"}},
    )
    out = daily.ensure_daily_objectives("moise")
    assert out["ok"] is True
    assert calls == []
    assert out["plans"] == []
    assert len(out["checklist"]) == len(out["goals"])
    assert all(c.get("skipped") for c in out["checklist"])


def test_signal_gate_creates_only_needed(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", False)
    monkeypatch.setattr(daily, "SIGNAL_GATE", True)
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily_need.json")
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "world.simulate.simulate_digital",
        lambda *a, **k: {"ok": True, "timeline": [], "event_rules": {"n_fired": 0}},
    )
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 1)

    def fake_sig(goal, uid):
        need = "codeur" in goal.casefold() or "slack" in goal.casefold()
        return {"need": need, "signal": 2 if need else 0, "kind": "codeur"}

    monkeypatch.setattr(daily, "goal_signal", fake_sig)
    calls = []
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda uid, goal="", **kw: calls.append(goal)
        or {"ok": True, "data": {"id": f"p-{len(calls)}"}},
    )
    out = daily.ensure_daily_objectives("moise")
    assert len(calls) == 1
    assert "Codeur" in calls[0] or "Slack" in calls[0]
    assert len(out["plans"]) == 1


def test_ensure_seeds_veille(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", True)
    monkeypatch.setattr(daily, "SIGNAL_GATE", False)
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily.json")
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda *a, **k: {"ok": True, "data": {"id": "x"}},
    )
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "world.simulate.simulate_digital",
        lambda *a, **k: {"ok": True, "timeline": [], "event_rules": {"n_fired": 0}},
    )
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 2)

    called = {}

    def fake_veille(uid):
        called["uid"] = uid
        return {"ok": True, "seeds_added": 3}

    monkeypatch.setattr(
        "session.themes.apply_veille_to_exploration", fake_veille
    )
    out = daily.ensure_daily_objectives("moise")
    assert out["veille_seeded"] is True
    assert called["uid"] == "moise"
    assert daily.VEILLE_REVIEW_GOAL in out["goals"]


def test_ensure_runs_counterfactual_before_plans(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", False)
    monkeypatch.setattr(daily, "SIGNAL_GATE", False)
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily_cf.json")
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 0)
    order: list[str] = []

    def fake_sim(uid, **kw):
        order.append("sim")
        assert kw.get("overrides") == {"mail.utile_pending": 0.0}
        return {
            "ok": True,
            "timeline": [{"kind": "contrefactuel"}],
            "event_rules": {"n_fired": 1},
        }

    def fake_plan(uid, goal="", **kw):
        order.append("plan")
        return {"ok": True, "data": {"id": "p"}}

    monkeypatch.setattr("world.simulate.simulate_digital", fake_sim)
    monkeypatch.setattr("tools.notify.ensure_world_plan", fake_plan)

    out = daily.ensure_daily_objectives("moise")
    assert out["counterfactual"]["ok"] is True
    assert out["counterfactual"]["n_event_rules"] == 1
    assert order[0] == "sim"
    assert "plan" in order


def test_tool_in_auto_safe():
    from causality.engine import AUTO_SAFE_TOOLS

    assert "ensure_daily_objectives" in AUTO_SAFE_TOOLS


def test_manual_catalog_has_daily_pack():
    from causality.manual_rules import list_manual_catalog

    keys = {r["key"] for r in list_manual_catalog()["rules"]}
    assert "daily_pack" in keys
