"""Exploration web → candidats outils (filtre, pas de graphe)."""

from __future__ import annotations

from world import tool_explore as te


def test_extract_filters_covered_and_noise():
    existing = {"web_search", "mail_list"}
    hits = [
        {
            "title": "Best AI tools 2024",
            "snippet": "A list of chatbots",
            "url": "https://example.com/a",
        },
        {
            "title": "Gmail API for reading inbox",
            "snippet": "Send and list email with Gmail",
            "url": "https://example.com/gmail",
        },
        {
            # Domaines hors registre (whisper/pdf OCR déjà couverts)
            "title": "Mastodon bot connector for agents",
            "snippet": "Post and read mastodon timelines via API integration",
            "url": "https://example.com/mastodon",
        },
        {
            "title": "RSS podcast feed reader library",
            "snippet": "Parse podcast RSS feeds for AI assistants",
            "url": "https://example.com/rss",
        },
    ]
    cands = te.extract_candidates(hits, existing=existing)
    slugs = {c["name_slug"] for c in cands}
    assert any("mastodon" in s for s in slugs) or any(
        "rss" in s or "podcast" in s for s in slugs
    )
    # gmail déjà couvert par registre → pas dans candidats
    assert not any("gmail" in s for s in slugs)


def test_is_tool_explore_utterance():
    assert te.is_tool_explore_utterance(
        "explore les outils dont tu as besoin"
    )
    assert te.is_tool_explore_utterance("cherche des outils utiles")
    assert not te.is_tool_explore_utterance("trie mes mails")


def test_explore_dry_run_no_propose(monkeypatch):
    def fake_search(uid, q, max_results=5):
        return {
            "ok": True,
            "count": 1,
            "data": [
                {
                    # Hors couverture registre (github_rest / weather déjà là)
                    "title": "LinkedIn outreach connector for agents",
                    "snippet": "linkedin integration plugin to draft posts",
                    "url": "https://example.com/li",
                }
            ],
        }

    monkeypatch.setattr(
        "tools.web_search.web_search", fake_search
    )
    monkeypatch.setattr(te, "_existing_slugs", lambda uid: set())
    out = te.explore_tool_needs("u", dry_run=True, max_propose=3)
    assert out["ok"]
    assert out["dry_run"]
    assert out["graph_writes"] == 0
    assert out["candidates"]
