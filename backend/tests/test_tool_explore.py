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
            "title": "Whisper speech-to-text for agents",
            "snippet": "Open source STT transcription tool for AI bots",
            "url": "https://example.com/whisper",
        },
        {
            "title": "PDF OCR invoice extractor library",
            "snippet": "OCR PDF documents and parse invoices",
            "url": "https://example.com/pdf",
        },
    ]
    cands = te.extract_candidates(hits, existing=existing)
    slugs = {c["name_slug"] for c in cands}
    assert any("whisper" in s or "speech" in s or "transcri" in s for s in slugs) or any(
        "pdf" in s or "ocr" in s for s in slugs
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
                    "title": "GitHub API automation for agents",
                    "snippet": "Create issues via github integration",
                    "url": "https://example.com/gh",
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
