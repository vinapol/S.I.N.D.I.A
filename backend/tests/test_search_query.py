"""Reformulation query web + filet correct_intent SEARCH_WEB."""

from __future__ import annotations

from input.parse_guard import correct_intent, fast_path, wants_web_search
from input.search_query import deterministic_search_query, rewrite_search_query


def test_deterministic_strips_polite():
    q = deterministic_search_query(
        "Tu peux me chercher des sites de prospection freelance ?",
        None,
    )
    assert "prospection" in q.lower()
    assert not q.lower().startswith("tu peux")


def test_rewrite_fallback_on_llm_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ollama down")

    monkeypatch.setattr("input.ollama_chat.ollama_chat", boom)
    q = rewrite_search_query(
        "Où trouver des plateformes freelance dev ?",
        "plateformes freelance",
    )
    assert "freelance" in q.lower()


def test_rewrite_uses_llm_when_ok(monkeypatch):
    monkeypatch.setattr(
        "input.ollama_chat.ollama_chat",
        lambda *a, **k: "plateformes freelance développeur France",
    )
    # Fallback volontairement trop long / douteux → force LLM
    q = rewrite_search_query(
        "Où trouver des plateformes freelance dev et aussi des annonces tech "
        "en France Belgique Suisse pour missions longues ?",
        None,
    )
    assert q == "plateformes freelance développeur France"


def test_rewrite_skips_llm_when_query_clean(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM ne doit pas être appelé")

    monkeypatch.setattr("input.ollama_chat.ollama_chat", boom)
    q = rewrite_search_query(
        "Tu peux me chercher des sites de prospection freelance ?",
        "sites de prospection freelance",
    )
    assert q == "sites de prospection freelance"


def test_fast_path_polite_search():
    cases = [
        "Tu peux me chercher des sites de prospections pour freelance ?",
        "Trouve-moi des plateformes freelance dev",
        "Recherche sur internet des sites de prospection",
        "cherche embeddings nomic",
    ]
    for msg in cases:
        hit = fast_path(msg)
        assert hit is not None, msg
        assert hit[0] == "SEARCH_WEB", (msg, hit[0])
        assert hit[1].get("query"), msg


def test_correct_intent_salvages_external_info():
    intent, payload = correct_intent(
        "Quels sites pour prospecter en IT ?",
        "CHITCHAT",
        {},
    )
    assert intent == "SEARCH_WEB"
    assert "prospect" in (payload.get("query") or "").lower() or "IT" in (
        payload.get("query") or ""
    )


def test_wants_web_search_blocks_local():
    assert not wants_web_search("cherche mon fichier budget dans le drive")
    assert wants_web_search("où trouver des alternatives à Notion")
