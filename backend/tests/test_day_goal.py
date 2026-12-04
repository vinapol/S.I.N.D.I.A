"""DayGoal MVP — mandat journée + bind exploration + inbox."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from input.parse_guard import fast_path
from world import day_goal


@pytest.fixture()
def isolated_day_goal(tmp_path, monkeypatch):
    monkeypatch.setattr(day_goal, "_DATA", tmp_path)
    monkeypatch.setattr(day_goal, "_STATE_PATH", tmp_path / "day_goals.json")
    return tmp_path


def test_fast_path_set_day_goal_freelance():
    hit = fast_path("cherche opportunités freelance")
    assert hit is not None
    assert hit[0] == "SET_DAY_GOAL"


def test_fast_path_set_day_goal_journee():
    hit = fast_path("passe ta journée à chercher des missions freelance")
    assert hit is not None
    assert hit[0] == "SET_DAY_GOAL"


def test_fast_path_day_goal_status():
    hit = fast_path("statut mandat")
    assert hit is not None
    assert hit[0] == "DAY_GOAL_STATUS"


def test_set_and_increment(isolated_day_goal, monkeypatch):
    monkeypatch.setattr(
        day_goal,
        "bind_exploration",
        lambda uid, goal=None: {"ok": True, "active": True, "sujets": (goal or {}).get("topics")},
    )
    out = day_goal.set_day_goal("moise", goal="cherche opportunités freelance React")
    assert out["ok"]
    assert out["active"]
    assert out["goal"]["kind"] == "freelance_search"
    topics = out["goal"]["topics"]
    assert any("React" in t or "react" in t.casefold() for t in topics) or any(
        "freelance" in t.casefold() for t in topics
    )

    inc = day_goal.increment_day_goal("moise", content="ajoute Malt")
    assert inc["ok"]
    assert any("Malt" in t or "malt" in t.casefold() for t in inc["goal"]["topics"])

    st = day_goal.day_goal_status("moise")
    assert st["active"]
    assert "Mandat" in (st.get("reply") or "")


def test_inbox_dedup(isolated_day_goal):
    a = day_goal.add_opportunity(
        "moise",
        title="Mission React",
        url="https://example.com/job/1",
        snippet="TJM 500",
        source="test",
    )
    assert a["added"]
    b = day_goal.add_opportunity(
        "moise",
        title="Mission React bis",
        url="https://example.com/job/1",
        snippet="dup",
        source="test",
    )
    assert b.get("deduplique")
    listed = day_goal.list_day_opportunities("moise")
    assert listed["count"] == 1


def test_list_opportunities_tolerates_none_limit_and_score(isolated_day_goal):
    """prepare_args peut passer limit=None ; score peut manquer en inbox persistée."""
    day_goal.add_opportunity(
        "moise",
        title="Avec score",
        url="https://example.com/job/scored",
        snippet="ok",
        source="test",
        score=0.9,
    )
    st = day_goal._load()
    bucket = (st.get("users") or {})["moise"]
    bucket["opportunities"].append(
        {
            "id": "orphan-none-score",
            "title": "Sans score",
            "url": "https://example.com/job/noscore",
            "snippet": "",
            "source": "legacy",
            "query": None,
            "score": None,
            "at": day_goal._now(),
            "day": day_goal._today(),
            "status": "new",
        }
    )
    day_goal._save(st)

    listed = day_goal.list_day_opportunities("moise", limit=None)
    assert listed["ok"]
    assert listed["count"] == 2
    assert len(listed["data"]) == 2
    assert "opportunité" in (listed.get("reply") or "").casefold()

    from core.replies import prepare_args

    args = prepare_args("list_day_opportunities", {"user_id": "moise"})
    assert args.get("limit") == 20
    via_dispatch = day_goal.list_day_opportunities(**args)
    assert via_dispatch["count"] == 2


def test_ingest_seed_requires_active(isolated_day_goal, monkeypatch):
    monkeypatch.setattr(
        day_goal,
        "bind_exploration",
        lambda *a, **k: {"ok": True},
    )
    skip = day_goal.ingest_seed_hits(
        "moise",
        queries=["x"],
        hits=[{"url": "https://ex.com/a", "title": "A", "snippet": ""}],
    )
    assert skip.get("skipped")

    day_goal.set_day_goal("moise", goal="cherche missions freelance", bind=False)
    ok = day_goal.ingest_seed_hits(
        "moise",
        queries=["mission freelance"],
        hits=[
            {
                "url": "https://ex.com/b",
                "title": "Offre",
                "snippet": "Python",
                "score": 0.8,
            }
        ],
    )
    assert ok.get("added") == 1
    assert day_goal.list_day_opportunities("moise")["count"] == 1


def test_collect_topics_prefers_day_goal(isolated_day_goal, monkeypatch):
    monkeypatch.setattr(
        day_goal,
        "bind_exploration",
        lambda *a, **k: {"ok": True},
    )
    day_goal.set_day_goal(
        "moise",
        goal="cherche opportunités freelance",
        topics=["mission freelance React"],
        bind=False,
    )
    from exploration.search_seed import collect_topics

    tops = collect_topics({"sujets": ["autre"]}, user_id="moise")
    assert tops[0] == "mission freelance React"


def test_persist_roundtrip(isolated_day_goal, monkeypatch):
    monkeypatch.setattr(
        day_goal,
        "bind_exploration",
        lambda *a, **k: {"ok": True},
    )
    day_goal.set_day_goal("moise", goal="cherche opportunités freelance", bind=False)
    path: Path = day_goal._STATE_PATH
    assert path.exists()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "moise" in (raw.get("users") or {})
