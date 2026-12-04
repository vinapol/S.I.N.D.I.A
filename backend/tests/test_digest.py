"""Digests matin / soir — mocks légers."""

from __future__ import annotations

import world.digest as digest


def test_compose_evening_text():
    t = digest.compose_evening_text(
        open_goals=["[HITL] Tri mail", "[AUTO] Revue graphe"],
        open_n=2,
        recent_facts=["Moïse aime le café", "Techer pipeline Slack"],
        pending_invoices=[
            {"id": "abc", "invoice_number": "FAC-202612-0001"},
        ],
    )
    assert "Résumé du soir" in t
    assert "2 plans" in t
    assert "Tri mail" in t
    assert "café" in t
    assert "FAC-202612-0001" in t


def test_compose_evening_empty():
    t = digest.compose_evening_text(open_goals=[], open_n=0, recent_facts=[])
    assert "Aucun plan" in t


def test_run_morning_digest(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", True)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest.json")

    pack_calls = []

    def fake_ensure(uid, force=False, **kw):
        pack_calls.append({"uid": uid, "force": force})
        return {
            "ok": True,
            "deduplique": True,
            "day": "2026-11-30",
            "goals": ["a", "b"],
            "plans": [{"goal": "a"}],
            "open": 1,
            "veille_seeded": False,
        }

    announce_calls = []

    def fake_announce(uid, **kw):
        announce_calls.append({"uid": uid, **kw})
        return {"ok": True, "kind": "daily", "text": "Briefing du jour : 2 objectifs."}

    monkeypatch.setattr(
        "world.daily_objectives.ensure_daily_objectives", fake_ensure
    )
    monkeypatch.setattr(
        "world.daily_objectives.status",
        lambda uid: {
            "goals": ["a", "b"],
            "self_improve": "x",
            "open": 1,
            "veille_seeded": False,
        },
    )
    monkeypatch.setattr(
        "world.daily_objectives.pack_goals_for", lambda *a, **k: ["a", "b"]
    )
    monkeypatch.setattr(
        "world.daily_objectives.self_improve_goal_for", lambda *a, **k: "x"
    )
    monkeypatch.setattr("world.briefing.announce_daily_pack", fake_announce)

    out = digest.run_morning_digest("moise")
    assert out["ok"] is True
    assert out["kind"] == "morning"
    assert pack_calls and pack_calls[0]["uid"] == "moise"
    assert announce_calls  # pack déjà présent → announce
    assert out.get("last", {}).get("kind") == "morning"
    st = digest.status("moise")
    assert st["last_morning"]["kind"] == "morning"


def test_run_morning_skips_double_announce_after_fresh_seed(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", True)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest2.json")

    def fake_ensure(uid, force=False, **kw):
        return {
            "ok": True,
            "day": "2026-11-30",
            "goals": ["g"],
            "plans": [],
            "open": 0,
            "briefing": {"ok": True, "text": "déjà annoncé"},
        }

    announce_calls = []
    monkeypatch.setattr(
        "world.daily_objectives.ensure_daily_objectives", fake_ensure
    )
    monkeypatch.setattr(
        "world.briefing.announce_daily_pack",
        lambda *a, **k: announce_calls.append(1) or {"ok": True},
    )
    out = digest.run_morning_digest("moise")
    assert out["ok"] is True
    assert announce_calls == []  # briefing déjà ok dans pack
    assert "déjà annoncé" in (out.get("text") or "")


def test_run_evening_digest(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", True)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest3.json")
    monkeypatch.setattr(
        digest,
        "_open_plans_summary",
        lambda uid, limit=12: (
            ["[HITL] Agenda"],
            1,
            [{"id": "p1", "goal": "[HITL] Agenda", "scenario": "organisation"}],
        ),
    )
    monkeypatch.setattr(
        digest,
        "_recent_facts_summary",
        lambda uid, limit=5: ["Fait A"],
    )
    monkeypatch.setattr(
        "world.predict.predict_brief_line",
        lambda uid: None,
    )

    announced = {}

    def fake_announce(uid, text, **kw):
        announced["uid"] = uid
        announced["text"] = text
        announced["kind"] = kw.get("kind")
        return {"ok": True, "kind": "evening", "text": text}

    monkeypatch.setattr("world.briefing.announce", fake_announce)

    out = digest.run_evening_digest("moise")
    assert out["ok"] is True
    assert out["kind"] == "evening"
    assert out["open"] == 1
    assert announced["kind"] == "evening"
    assert "Résumé du soir" in announced["text"]
    assert "Fait A" in announced["text"]
    assert digest.status("moise")["last_evening"]["kind"] == "evening"


def test_run_digest_kind_router(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", True)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest4.json")
    monkeypatch.setattr(
        digest,
        "run_morning_digest",
        lambda *a, **k: {"ok": True, "kind": "morning"},
    )
    monkeypatch.setattr(
        digest,
        "run_evening_digest",
        lambda *a, **k: {"ok": True, "kind": "evening"},
    )
    assert digest.run_digest("matin")["kind"] == "morning"
    assert digest.run_digest("soir")["kind"] == "evening"
    assert digest.run_digest("nope")["ok"] is False


def test_run_pack_slots(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", True)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest_pack.json")
    monkeypatch.setattr(
        digest,
        "run_morning_digest",
        lambda *a, **k: {"ok": True, "kind": "morning"},
    )
    monkeypatch.setattr(
        digest,
        "run_evening_digest",
        lambda *a, **k: {"ok": True, "kind": "evening"},
    )
    m = digest.run_pack("moise", slot="morning")
    assert m["slot"] == "morning" and m["kind"] == "morning"
    e = digest.run_pack("moise", slot="soir")
    assert e["slot"] == "evening"
    both = digest.run_pack("moise", slot="both")
    assert both["slot"] == "both"
    assert both["morning"]["kind"] == "morning"
    assert both["evening"]["kind"] == "evening"
    bad = digest.run_pack("moise", slot="nope")
    assert bad["ok"] is False


def test_scheduler_dedup_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest5.json")
    day = "2026-11-30"
    monkeypatch.setattr(digest, "_today_local", lambda: day)
    assert not digest._already_fired("moise", "morning", day)
    digest._record_run("moise", "morning", {"ok": True, "text": "x"})
    assert digest._already_fired("moise", "morning", day)
    assert not digest._already_fired("moise", "evening", day)


def test_inactive_skips(monkeypatch, tmp_path):
    monkeypatch.setattr(digest, "ACTIVE", False)
    monkeypatch.setattr(digest, "_STATE_PATH", tmp_path / "digest6.json")
    out = digest.run_morning_digest("moise")
    assert out.get("skipped") is True
    out2 = digest.run_evening_digest("moise")
    assert out2.get("skipped") is True
