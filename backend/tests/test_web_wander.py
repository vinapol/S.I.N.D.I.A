"""Tests déterministes de l'errance web (file + ingest mocké)."""

from __future__ import annotations

from exploration import web_wander as ww
from input.parse_guard import fast_path


def test_normalize_url():
    assert ww.normalize_url("https://ex.com/a#frag") == "https://ex.com/a"
    assert ww.normalize_url("www.ex.com/x") == "https://www.ex.com/x"
    assert ww.normalize_url("not-a-url") == ""
    assert ww.normalize_url("https://ex.com/a).") == "https://ex.com/a"


def test_extract_urls_from_text():
    urls = ww.extract_urls_from_text(
        "voir https://a.com/x et https://b.com/y). aussi www.c.com/z"
    )
    assert "https://a.com/x" in urls
    assert "https://b.com/y" in urls
    assert "https://www.c.com/z" in urls


def test_enqueue_dedup_and_cap(monkeypatch):
    monkeypatch.setattr(ww, "MAX_QUEUE", 3)
    state: dict = {}
    assert ww.enqueue_links(state, ["https://a.com/1", "https://a.com/1"], seed=True) == 1
    assert ww.enqueue_links(state, ["https://a.com/2", "https://a.com/3", "https://a.com/4"]) == 2
    assert len(state["web_links"]) == 3
    assert ww.web_stats(state)["pending"] == 3


def test_enqueue_reseed_reactivates():
    state: dict = {
        "web_links": [
            {"url": "https://a.com/1", "statut": "skipped", "seed": True}
        ]
    }
    assert ww.enqueue_links(state, ["https://a.com/1"], seed=True) == 1
    assert state["web_links"][0]["statut"] == "pending"


def test_step_web_ingest_and_follow(monkeypatch):
    monkeypatch.setattr(ww, "MAX_FOLLOW", 2)

    def fake_read(_uid, url):
        return {
            "ok": True,
            "url": url,
            "title": "Page test",
            "data": [
                {
                    "title": "Page test",
                    "url": url,
                    "text": (
                        "Python est un langage. "
                        "Voir aussi https://ex.com/suite et https://other.com/x."
                    ),
                }
            ],
        }

    ingest_calls: list[dict] = []

    def fake_ingest(**kwargs):
        ingest_calls.append(kwargs)
        return {
            "ok": True,
            "faits_count": 2,
            "candidates_count": 1,
            "ignores_count": 0,
        }

    state: dict = {}
    ww.enqueue_links(state, ["https://ex.com/start"], seed=True)
    res = ww.step_web(
        state,
        user_id="moise",
        read_fn=fake_read,
        ingest_fn=fake_ingest,
    )
    assert res["ok"] is True
    assert res["facts"] == 2
    assert res["followed"] == 1  # same-host only
    assert state["web_facts_total"] == 2
    assert ingest_calls[0]["source"] == "web:https://ex.com/start"
    stats = ww.web_stats(state)
    assert stats["done"] == 1
    assert stats["pending"] == 1  # https://ex.com/suite


def test_step_web_seed_bypasses_sujets():
    """Un lien collé par l'utilisateur (seed) est toujours lu."""
    def fake_read(_uid, url):
        return {
            "ok": True,
            "url": url,
            "title": "Cuisine",
            "data": [{"title": "Cuisine", "url": url, "text": "Recette de tarte."}],
        }

    state: dict = {}
    ww.enqueue_links(state, ["https://ex.com/food"], seed=True)
    res = ww.step_web(
        state,
        sujets=["structures"],
        read_fn=fake_read,
        ingest_fn=lambda **_: {
            "ok": True,
            "faits_count": 1,
            "candidates_count": 0,
            "ignores_count": 0,
        },
    )
    assert res.get("ok") is True
    assert not res.get("skipped")
    assert state["web_links"][0]["statut"] == "done"


def test_step_web_follow_skip_hors_sujets():
    """Un lien découvert (non-seed) hors sujets est sauté."""
    def fake_read(_uid, url):
        return {
            "ok": True,
            "url": url,
            "title": "Cuisine",
            "data": [{"title": "Cuisine", "url": url, "text": "Recette de tarte."}],
        }

    state: dict = {
        "web_links": [
            {
                "url": "https://ex.com/food",
                "statut": "pending",
                "seed": False,
            }
        ]
    }
    res = ww.step_web(
        state,
        sujets=["structures"],
        read_fn=fake_read,
        ingest_fn=lambda **_: {"ok": True, "faits_count": 0},
    )
    assert res.get("skipped") is True
    assert state["web_links"][0]["statut"] == "skipped"


def test_step_web_failed_read():
    state: dict = {}
    ww.enqueue_links(state, ["https://ex.com/404"], seed=True)
    res = ww.step_web(
        state,
        read_fn=lambda *_a, **_k: {"ok": False, "error": "404"},
        ingest_fn=lambda **_: {"ok": True, "faits_count": 0},
    )
    assert res["ok"] is False
    assert ww.web_stats(state)["failed"] == 1


def test_fast_path_explore_url():
    i, p = fast_path("explore https://example.com/docs")
    assert i == "EXPLORE_WEB"
    assert "https://example.com/docs" in (p.get("urls") or [])


def test_fast_path_bare_url():
    i, p = fast_path("https://example.com/a")
    assert i == "EXPLORE_WEB"
    assert p.get("urls")


def test_fast_path_sujets_still_works():
    i, p = fast_path("explore le sujet structures")
    assert i == "EXPLORE_SUJETS"
    assert "structures" in (p.get("sujets") or [])
