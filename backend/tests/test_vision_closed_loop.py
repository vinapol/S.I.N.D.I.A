"""MVP-2.4 — inventaire scène + track reanalyze."""

from __future__ import annotations

from perception import vision
from tools.analyze_image import analyze_image


def test_track_needs_reanalyze_unknown():
    out = vision.track_needs_reanalyze("moise", "trk-does-not-exist-xyz")
    assert out["ok"] is True
    assert out["reanalyze"] is True


def test_track_stable_skips(monkeypatch):
    tid = "trk-stable-test"
    vision.upsert_track("moise", tid, label="tasse", score=0.9)
    out = vision.track_needs_reanalyze("moise", tid, max_age_s=3600)
    assert out["reanalyze"] is False
    assert out.get("label") == "tasse"


def test_scene_inventory_via_tool():
    vision.upsert_track("moise", "trk-inv-1", label="verre", score=0.8)
    out = analyze_image("moise", action="scene_inventory", query="qu'est-ce qu'il y a sur la table ?")
    assert out["ok"] is True
    assert out.get("action") == "scene_inventory"
    assert "reply" in out


def test_fast_path_vision():
    from input.parse_guard import fast_path

    hit = fast_path("qu'est-ce qu'il y a sur la table ?")
    assert hit is not None
    assert hit[0] == "VISION"
    assert hit[1].get("action") == "scene_inventory"
