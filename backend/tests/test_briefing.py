"""Briefing proactif — texte, dédup jour, pending chat."""

from __future__ import annotations

import world.briefing as br


def test_compose_daily_text():
    t = br.compose_daily_text(
        goals=["a", "b", "c"],
        self_improve="Valider les relation_candidates pending (dont veille)",
        veille_seeds=10,
        open_plans=5,
        hitl_created=2,
    )
    assert "3 objectifs" in t
    assert "Auto-amélioration" in t
    assert "10 pages" in t
    assert "2 plans HITL" in t

    t0 = br.compose_daily_text(goals=["a"], hitl_created=0)
    assert "Aucun plan HITL" in t0


def test_announce_dedup(monkeypatch, tmp_path):
    monkeypatch.setattr(br, "ACTIVE", True)
    monkeypatch.setattr(br, "TTS_ON", False)
    monkeypatch.setattr(br, "_STATE_PATH", tmp_path / "briefing.json")
    monkeypatch.setattr(br, "_notify", lambda *a, **k: None)
    monkeypatch.setattr(br, "_speak_async", lambda *a, **k: None)

    out1 = br.announce("moise", "Briefing test du matin pour Sindia.", kind="daily")
    assert out1["ok"] is True
    assert out1.get("deduplique") is not True

    out2 = br.announce("moise", "Briefing test du matin pour Sindia.", kind="daily")
    assert out2.get("deduplique") is True

    pending = br.consume_pending_for_chat("moise")
    assert "Briefing test" in (pending or "")
    assert br.consume_pending_for_chat("moise") is None


def test_chitchat_injects_briefing(monkeypatch, tmp_path):
    monkeypatch.setattr(br, "ACTIVE", True)
    monkeypatch.setattr(br, "TTS_ON", False)
    monkeypatch.setattr(br, "_STATE_PATH", tmp_path / "briefing2.json")
    monkeypatch.setattr(br, "_notify", lambda *a, **k: None)
    monkeypatch.setattr(br, "_speak_async", lambda *a, **k: None)
    br.announce("moise", "Pack du jour prêt avec veille marché.", kind="daily")

    from input.chitchat import _build_messages

    # « salut » = social → skip briefing ; message neutre pour injecter
    msgs = _build_messages("où en est le pack du jour ?", "moise", [], None)
    sys_blobs = " ".join(m["content"] for m in msgs if m["role"] == "system")
    assert "Pack du jour" in sys_blobs


def test_daily_pack_calls_briefing(monkeypatch, tmp_path):
    import world.daily_objectives as daily

    monkeypatch.setattr(daily, "ACTIVE", True)
    monkeypatch.setattr(daily, "VEILLE_ACTIVE", False)
    monkeypatch.setattr(daily, "_STATE_PATH", tmp_path / "daily.json")
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda *a, **k: {"ok": True, "data": {"id": "1"}},
    )
    monkeypatch.setattr(
        "world.simulate.simulate_digital",
        lambda *a, **k: {"ok": True, "timeline": [], "event_rules": {"n_fired": 0}},
    )
    monkeypatch.setattr(daily, "count_open_plans", lambda *a, **k: 3)

    called = {}

    def fake_announce(uid, **kw):
        called["uid"] = uid
        called["kw"] = kw
        return {"ok": True, "kind": "daily"}

    monkeypatch.setattr("world.briefing.announce_daily_pack", fake_announce)
    out = daily.ensure_daily_objectives("moise")
    assert called["uid"] == "moise"
    assert out.get("briefing", {}).get("ok") is True
