"""Prior graphe — recall ordonné + hints mail."""

from __future__ import annotations

from world import graph_prior as gp


def test_recall_prioritizes_named_pairs(monkeypatch):
    monkeypatch.setattr(
        gp,
        "get_graph",
        lambda _uid: {
            "pairs": {
                ("capitale_de", "paris", "france"),
                ("ville×pay", "paris", "france"),
            },
            "instances": {
                ("paris", "ville"),
                ("paris", "lieu"),
                ("paris", "mammifere"),  # bruit taxonomique éventuel
                ("factcreate", "basemodel"),
            },
            "subsets": {("factcreate", "basemodel"), ("ville", "lieu")},
            "rules": set(),
            "negatives": set(),
        },
    )
    lines = gp.recall_lines("u", "capitale de la France et Paris", limit=8)
    texts = [r["content"] for r in lines]
    assert any("capitale" in t for t in texts)
    assert texts[0].startswith("paris est la capitale")
    assert not any("basemodel" in t.casefold() for t in texts)
    assert not any("factcreate" in t.casefold() for t in texts)


def test_recall_mozart_pair_before_taxonomy(monkeypatch):
    monkeypatch.setattr(
        gp,
        "get_graph",
        lambda _uid: {
            "pairs": {("joue_de", "mozart", "piano")},
            "instances": {
                ("mozart", "humain"),
                ("mozart", "animal"),
                ("mozart", "mammifere"),
                ("mozart", "primate"),
                ("mozart", "compositeur"),
            },
            "subsets": set(),
            "rules": set(),
            "negatives": set(),
        },
    )
    lines = gp.recall_lines("u", "mozart joue de quoi", limit=4)
    assert lines[0]["content"].startswith("mozart joue de piano")


def test_mail_entity_utile_boost(monkeypatch):
    monkeypatch.setattr(
        gp,
        "get_graph",
        lambda _uid: {
            "pairs": set(),
            "instances": {("acme", "client"), ("alice", "humain")},
            "subsets": set(),
            "rules": set(),
            "negatives": set(),
        },
    )
    h = gp.mail_entity_hints(
        "u",
        from_addr="Alice <alice@acme.io>",
        subject="Devis site",
        snippet="",
    )
    assert h["utile_boost"] > 0
    assert any("graphe" in r for r in h["reasons"])


def test_mail_entity_promo_boost(monkeypatch):
    monkeypatch.setattr(
        gp,
        "get_graph",
        lambda _uid: {
            "pairs": set(),
            "instances": {("newsflash", "newsletter")},
            "subsets": set(),
            "rules": set(),
            "negatives": set(),
        },
    )
    h = gp.mail_entity_hints(
        "u",
        from_addr="newsflash@promo.example",
        subject="Soldes",
        snippet="",
    )
    assert h["promo_boost"] > 0


def test_classify_row_uses_graph(monkeypatch):
    from session.mail_triage import classify_row

    monkeypatch.setattr(
        "world.graph_prior.mail_entity_hints",
        lambda *_a, **_k: {
            "utile_boost": 0.4,
            "promo_boost": 0.0,
            "reasons": ["graphe: acme est client"],
            "entities": ["acme"],
            "lines": [],
        },
    )
    out = classify_row(
        {
            "from": "bob@acme.io",
            "subject": "RDV",
            "snippet": "",
            "label_ids": [],
        },
        prior={"user_id": "moise"},
    )
    assert "graphe: acme est client" in out["reasons"]
    assert out["score"] >= 0.25
