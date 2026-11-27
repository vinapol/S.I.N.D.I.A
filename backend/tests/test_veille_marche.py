"""Veille marché — JSON, apply seeds, plafond journalier web, bloque auto-HITL."""

from __future__ import annotations

from datetime import datetime, timezone

import exploration.web_wander as ww
import memory.auto_accept as aa
from session import themes


def test_load_veille_has_seeds_and_sujets():
    data = themes.load_veille()
    assert data.get("sujets")
    assert "veille" in data["sujets"] or "codeur" in data["sujets"]
    assert len(data.get("seeds") or []) >= 3
    assert data.get("ancrage_symboles")


def test_apply_veille_enqueues(monkeypatch):
    monkeypatch.setattr(themes, "VEILLE_ACTIVE", True)
    set_calls = []
    link_calls = []

    monkeypatch.setattr(
        "exploration.engine.set_sujets",
        lambda sujets: set_calls.append(sujets) or {"sujets": sujets},
    )
    monkeypatch.setattr(
        "exploration.engine.add_web_links",
        lambda urls, start_if_idle=True: link_calls.append(urls)
        or {"ok": True, "links_added": len(urls), "sujets": []},
    )

    out = themes.apply_veille_to_exploration("moise")
    assert out["ok"] is True
    assert out["seeds_added"] >= 1
    assert set_calls and "veille" in set_calls[0]
    assert link_calls and link_calls[0][0].startswith("http")


def test_apply_veille_inactive(monkeypatch):
    monkeypatch.setattr(themes, "VEILLE_ACTIVE", False)
    out = themes.apply_veille_to_exploration("moise")
    assert out.get("skipped") is True


def test_daily_budget_blocks_step(monkeypatch):
    monkeypatch.setattr(ww, "DAILY_MAX", 2)
    state = {
        "web_links": [
            {"url": "https://example.com/a", "statut": "pending", "seed": True},
        ],
        "web_day": {
            "date": datetime.now(timezone.utc).date().isoformat(),
            "done": 2,
        },
    }
    out = ww.step_web(state, user_id="moise", sujets=["veille", "codeur"])
    assert out.get("reason") == "daily_max"
    assert state["web_links"][0]["statut"] == "pending"


def test_step_web_tags_veille_source(monkeypatch):
    monkeypatch.setattr(ww, "DAILY_MAX", 10)
    state = {
        "web_links": [
            {
                "url": "https://example.com/veille",
                "statut": "pending",
                "seed": True,
            }
        ],
        "web_history": [],
    }

    def fake_read(_uid, url):
        return {
            "ok": True,
            "url": url,
            "title": "Codeur vDSI",
            "data": [{"text": "Les freelances codeur proposent du vdsi pme."}],
        }

    ingested = {}

    def fake_ingest(**kwargs):
        ingested.update(kwargs)
        return {"ok": True, "faits_count": 1, "candidates_count": 0}

    out = ww.step_web(
        state,
        user_id="moise",
        sujets=["veille", "codeur"],
        read_fn=fake_read,
        ingest_fn=fake_ingest,
    )
    assert out["ok"] is True
    assert ingested["source"].startswith("web:veille:")
    assert "veille" in ingested["tags"]
    assert int(state["web_day"]["done"]) == 1


def test_eligible_blocks_veille(monkeypatch):
    monkeypatch.setattr(aa, "ACTIVE", True)
    monkeypatch.setattr(aa, "MIN_SUPPORT", 1)
    monkeypatch.setattr(aa, "MIN_SOURCE", 0.5)
    assert not aa.eligible_relation(
        {"support": 9, "source": "web:veille:https://x"},
        source_confiance=1.0,
    )
    assert not aa.eligible_relation(
        {"support": 9, "source": "web:https://x", "tags": ["veille"]},
        source_confiance=1.0,
    )
    assert aa.is_veille_blocked("web:veille:https://codeur.com")
    assert aa.eligible_relation(
        {"support": 9, "source": "user"},
        source_confiance=1.0,
    )
