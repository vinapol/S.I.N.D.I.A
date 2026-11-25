"""Tests channels bureau (état local, sans Gmail/Slack réseau)."""

from __future__ import annotations

from perception import channels as ch


def test_alert_ack_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "_STATE_FILE", tmp_path / "channel_watch_state.json")
    state = ch._load_state()
    a = ch._push_alert(
        state, channel="mail", title="Test", body="hello", ref="1"
    )
    ch._save_state(state)
    listed = ch.list_alerts()
    assert listed["unacked"] >= 1
    assert any(x["id"] == a["id"] for x in listed["alerts"])
    assert ch.ack_alert(a["id"])["ok"] is True
    listed2 = ch.list_alerts()
    assert all(x["id"] != a["id"] for x in listed2["alerts"])


def test_slack_skipped_without_token(monkeypatch, tmp_path):
    monkeypatch.setattr(ch, "_STATE_FILE", tmp_path / "channel_watch_state.json")
    monkeypatch.setattr(ch, "SLACK_TOKEN", "")
    out = ch.collect_slack("moise")
    assert out.get("skipped") is True
