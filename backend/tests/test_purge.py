"""Purge auto mémoire + graphe — règles déterministes."""

from __future__ import annotations

from memory.auto_accept import AST_PAIR_RELS, eligible_relation
from memory.purge import (
    EXPLORATION_L2_SOURCE,
    NOISE_KINDS,
    SITE_OFFRE_SOURCE,
    _classify_fact_deletes,
    _filter_buckets,
)


def test_classify_loop_and_exploration():
    facts = [
        {"id": "1", "content": "journal", "source": "loop:code", "confiance": 1.0},
        {
            "id": "2",
            "content": "snippet",
            "source": EXPLORATION_L2_SOURCE,
            "confiance": 1.0,
        },
        {"id": "3", "content": "user fact", "source": "user", "confiance": 1.0},
    ]
    buckets = _classify_fact_deletes(facts)
    assert len(buckets["loop_journal"]) == 1
    assert buckets["loop_journal"][0]["id"] == "1"
    assert len(buckets["exploration_level2"]) == 1
    assert all(f["id"] != "3" for v in buckets.values() for f in v)


def test_classify_site_offre_keeps_one():
    facts = [
        {
            "id": "a",
            "content": "court",
            "source": SITE_OFFRE_SOURCE,
            "confiance": 1.0,
            "created_at": "2026-01-01",
        },
        {
            "id": "b",
            "content": "beaucoup plus long contenu offre",
            "source": SITE_OFFRE_SOURCE,
            "confiance": 1.0,
            "created_at": "2026-01-02",
        },
        {
            "id": "c",
            "content": "moyen xx",
            "source": SITE_OFFRE_SOURCE,
            "confiance": 1.0,
            "created_at": "2026-01-03",
        },
    ]
    buckets = _classify_fact_deletes(facts)
    losers = {f["id"] for f in buckets["site_offre_dup"]}
    assert losers == {"a", "c"}


def test_classify_exact_dedup():
    facts = [
        {
            "id": "1",
            "content": "Paris est la capitale",
            "source": "user",
            "confiance": 0.5,
            "created_at": "2026-01-01",
        },
        {
            "id": "2",
            "content": "  paris   est la capitale ",
            "source": "user",
            "confiance": 0.9,
            "created_at": "2026-01-02",
        },
    ]
    buckets = _classify_fact_deletes(facts)
    assert len(buckets["exact_dedup"]) == 1
    assert buckets["exact_dedup"][0]["id"] == "1"


def test_noise_kinds_exclude_exact_dedup():
    facts = [
        {"id": "1", "content": "journal", "source": "loop:code", "confiance": 1.0},
        {
            "id": "2",
            "content": "snippet",
            "source": EXPLORATION_L2_SOURCE,
            "confiance": 1.0,
        },
        {
            "id": "3",
            "content": "Paris est la capitale",
            "source": "user",
            "confiance": 0.5,
            "created_at": "2026-01-01",
        },
        {
            "id": "4",
            "content": "paris est la capitale",
            "source": "user",
            "confiance": 0.9,
            "created_at": "2026-01-02",
        },
    ]
    buckets = _filter_buckets(_classify_fact_deletes(facts), NOISE_KINDS)
    assert "exact_dedup" not in buckets or not buckets.get("exact_dedup")
    assert {f["id"] for v in buckets.values() for f in v} == {"1", "2"}


def test_eligible_blocks_ast_rels(monkeypatch):
    monkeypatch.setattr("memory.auto_accept.ACTIVE", True)
    monkeypatch.setattr("memory.auto_accept.MIN_SUPPORT", 1)
    monkeypatch.setattr("memory.auto_accept.MIN_SOURCE", 0.0)
    for rel in AST_PAIR_RELS:
        assert not eligible_relation(
            {"support": 99, "source": "user", "rel": rel},
            source_confiance=1.0,
        )
    assert eligible_relation(
        {"support": 99, "source": "user", "rel": "capitale_de"},
        source_confiance=1.0,
    )


def test_neo4j_purge_helpers_skippable():
    """Smoke Neo4j si up — sinon skip soft."""
    try:
        from graph.neo4j_store import preview_noise_pairs, get_driver

        get_driver()
    except Exception:
        return
    out = preview_noise_pairs("moise")
    assert out.get("ok")
    assert "count" in out
