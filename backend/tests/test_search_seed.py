"""Veille autonome — search_seed + gate pertinence."""

from __future__ import annotations

from exploration import search_seed
from exploration.relevance import score_hit


def test_build_queries_uses_current_year(monkeypatch):
    monkeypatch.setenv("SINDIA_NOW", "2031-05-01T00:00:00")
    qs = search_seed.build_queries(["alpha", "beta", "gamma"], limit=3)
    assert any("2031" in q for q in qs)
    assert all("2026" not in q for q in qs)


def test_build_queries_uses_topics():
    qs = search_seed.build_queries(
        ["freelance", "prospection", "codeur"], limit=2
    )
    assert 1 <= len(qs) <= 2
    blob = " ".join(qs).casefold()
    assert "freelance" in blob or "prospection" in blob or "codeur" in blob


def test_score_hit_llm_ok_above_threshold(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_RELEVANCE_MIN", "0.6")
    monkeypatch.setattr(
        "input.ollama_chat.ollama_chat",
        lambda *a, **k: '{"relevant": true, "score": 0.85, "reason": "ok"}',
    )
    out = score_hit(
        sujets=["freelance", "prospection"],
        title="Malt freelance",
        url="https://www.malt.fr",
        snippet="plateforme freelance IT",
    )
    assert out["ok"] and out["relevant"] and out["score"] >= 0.6


def test_score_hit_llm_error_rejects(monkeypatch):
    def boom(*a, **k):
        raise TimeoutError("timed out")

    monkeypatch.setattr("input.ollama_chat.ollama_chat", boom)
    out = score_hit(
        sujets=["freelance"],
        title="x",
        url="https://example.com",
        snippet="y",
    )
    assert out["ok"] is False
    assert out["relevant"] is False


def test_score_hit_bad_json_rejects(monkeypatch):
    monkeypatch.setattr(
        "input.ollama_chat.ollama_chat",
        lambda *a, **k: "pas du json",
    )
    out = score_hit(
        sujets=["freelance"],
        title="x",
        url="https://example.com",
        snippet="y",
    )
    assert out["ok"] is False


def test_step_enqueues_only_relevant(monkeypatch, tmp_path):
    from exploration import engine

    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(engine, "_STATE_FILE", tmp_path / "exploration_state.json")
    monkeypatch.setenv("WEB_SEARCH_SEED_AUTO", "1")
    monkeypatch.setenv("WEB_SEARCH_SEED_INTERVAL_S", "1")
    monkeypatch.setenv("WEB_SEARCH_SEED_MAX_PER_TICK", "5")
    monkeypatch.setenv("WEB_SEARCH_RELEVANCE_MIN", "0.6")

    engine.start(sujets=["freelance", "prospection"])

    def fake_search(user_id, query, max_results=None, skip_rewrite=False, content=None):
        return {
            "ok": True,
            "data": [
                {
                    "title": "Malt",
                    "url": "https://www.malt.fr/path",
                    "snippet": "freelance",
                },
                {
                    "title": "Pub random",
                    "url": "https://spam.example/ad",
                    "snippet": "casino",
                },
            ],
        }

    def fake_score(*, sujets, title, url, snippet):
        if "malt" in url:
            return {"ok": True, "relevant": True, "score": 0.9, "reason": "ok"}
        return {"ok": True, "relevant": False, "score": 0.1, "reason": "no"}

    monkeypatch.setattr("tools.web_search.web_search", fake_search)
    monkeypatch.setattr("exploration.relevance.score_hit", fake_score)
    monkeypatch.setattr(
        search_seed,
        "collect_topics",
        lambda state, user_id="moise": ["freelance", "prospection"],
    )

    out = search_seed.step(user_id="moise", force=True)
    assert out["ok"] and not out.get("skipped")
    assert out["retained"] == 1
    assert out["dropped"] >= 1
    assert any("malt.fr" in u for u in out.get("retained_urls") or [])
    assert all("spam.example" not in u for u in out.get("retained_urls") or [])
    st = engine.status()
    assert st["search_seed"]["retained"] >= 1


def test_step_dedup_known_url(monkeypatch, tmp_path):
    from exploration import engine

    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(engine, "_STATE_FILE", tmp_path / "exploration_state.json")
    monkeypatch.setenv("WEB_SEARCH_SEED_AUTO", "1")
    monkeypatch.setenv("WEB_SEARCH_SEED_INTERVAL_S", "1")

    engine.start(sujets=["freelance"])
    engine.add_web_links(["https://www.malt.fr/"], start_if_idle=True)

    monkeypatch.setattr(
        "tools.web_search.web_search",
        lambda *a, **k: {
            "ok": True,
            "data": [
                {
                    "title": "Malt",
                    "url": "https://www.malt.fr/",
                    "snippet": "freelance",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "exploration.relevance.score_hit",
        lambda **k: {"ok": True, "relevant": True, "score": 0.9, "reason": "ok"},
    )
    monkeypatch.setattr(
        search_seed,
        "collect_topics",
        lambda state, user_id="moise": ["freelance"],
    )

    out = search_seed.step(user_id="moise", force=True)
    assert out.get("skipped") is False
    assert out["retained"] == 0
    assert out["dropped"] >= 1


def test_step_skips_when_queue_full(monkeypatch, tmp_path):
    from exploration import engine

    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(engine, "_STATE_FILE", tmp_path / "exploration_state.json")
    monkeypatch.setenv("WEB_SEARCH_SEED_AUTO", "1")
    monkeypatch.setattr(search_seed, "PENDING_CAP", 5)
    # Sans DayGoal : queue_full reste un skip dur
    monkeypatch.setattr(
        "world.day_goal.get_day_goal",
        lambda user_id="moise": {"ok": True, "active": False},
    )

    engine.start()
    state = engine._load_state()
    state["web_links"] = [
        {"url": f"https://example.com/{i}", "statut": "pending"}
        for i in range(8)
    ]
    engine._save_state(state)
    out = search_seed.step(force=True)
    assert out.get("skipped") is True
    assert out.get("reason") == "queue_full"


def test_status_includes_search_seed(monkeypatch, tmp_path):
    from exploration import engine

    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(engine, "_STATE_FILE", tmp_path / "exploration_state.json")
    st = engine.status()
    assert "search_seed" in st
    assert "queries" in st["search_seed"]


def test_bootstrap_auto_starts(monkeypatch, tmp_path):
    from exploration import engine

    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(engine, "_STATE_FILE", tmp_path / "exploration_state.json")
    monkeypatch.setenv("WEB_SEARCH_SEED_AUTO", "1")
    monkeypatch.setenv("VEILLE_MARCHE_ACTIVE", "0")
    engine.stop()
    out = search_seed.bootstrap_auto()
    assert out.get("ok")
    assert out.get("started") is True
    assert engine.is_active()
