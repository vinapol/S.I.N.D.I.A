"""Moniteur système — snapshot psutil, route GET /system, narration template."""

from __future__ import annotations

from fastapi.testclient import TestClient

from auth.tokens import issue_token
from input.narrate import _template_reply
from main import app
from tools.sysmon import system_snapshot

client = TestClient(app)
client.headers.update({"Authorization": f"Bearer {issue_token('moise', ttl_s=3600)}"})


def test_system_snapshot_reel():
    r = system_snapshot()
    assert r["ok"] is True
    assert 0 <= r["cpu_pct"] <= 100
    assert r["n_cores"] >= 1
    assert 0 <= r["ram_pct"] <= 100
    assert r["ram_used_gib"] <= r["ram_total_gib"]
    assert len(r["top_mem"]) <= 5


def test_route_get_system():
    r = client.get("/system")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "cpu_pct" in body and "ram_pct" in body


def test_narration_system_stats():
    snap = {
        "ok": True,
        "cpu_pct": 12.0,
        "ram_pct": 48.5,
        "ram_used_gib": 7.6,
        "ram_total_gib": 15.4,
        "disk_pct": 61.0,
        "load5": 0.42,
    }
    t = _template_reply("system_stats", snap)
    assert t is not None
    assert "12" in t and "48.5" in t and "61" in t
    assert "0.42" in t


def test_narration_system_stats_echec():
    t = _template_reply("system_stats", {"ok": False})
    assert t == "Échec : mesures système indisponibles."


def test_dispatch_injecte_user_id():
    from core import dispatch as _dispatch

    out = _dispatch._run_tool(
        "system_stats", {"user_id": "moise"}, "état de la machine"
    )
    assert out["ok"] is True
    assert "cpu_pct" in out
