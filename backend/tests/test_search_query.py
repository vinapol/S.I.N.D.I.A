"""Reformulation query web + filet correct_intent SEARCH_WEB."""

from __future__ import annotations

from input.parse_guard import correct_intent, fast_path, wants_web_search
from input.search_query import (
    clean_search_query,
    detect_search_language,
    deterministic_search_query,
    resolve_search_region,
    rewrite_search_query,
)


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
        lambda *a, **k: "plateformes freelance développeur France Belgique Suisse",
    )
    # Fallback volontairement trop long / douteux → force LLM
    q = rewrite_search_query(
        "Où trouver des plateformes freelance dev et aussi des annonces tech "
        "en France Belgique Suisse pour missions longues ?",
        None,
    )
    assert q == "plateformes freelance développeur France Belgique Suisse"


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


def test_clean_strips_fluff_keeps_entity():
    assert clean_search_query("dernières actualités OpenAI") == "OpenAI"
    assert clean_search_query("cherche embeddings nomic") == "embeddings nomic"
    assert "recherche" in clean_search_query("recherche opérationnelle en France").casefold()
    cleaned_en = clean_search_query("latest news about Ollama releases")
    assert "Ollama" in cleaned_en and "latest" not in cleaned_en.casefold()
    assert "news" not in cleaned_en.casefold()
    # Que du fluff : on ne renvoie pas une query vide.
    assert "actualit" in clean_search_query("dernières actualités").casefold()


def test_detect_language_and_region(monkeypatch):
    assert detect_search_language("prévisions météo à Lyon demain") == "fr"
    assert detect_search_language("where to find the latest ollama release") == "en"
    monkeypatch.delenv("WEB_SEARCH_REGION", raising=False)
    monkeypatch.delenv("WEB_SEARCH_REGION_EN", raising=False)
    monkeypatch.delenv("WEB_SEARCH_REGION_FROM_LANG", raising=False)
    assert resolve_search_region("prévisions météo à Lyon") == ("fr-fr", "fr")
    assert resolve_search_region("where to find the latest ollama release") == (
        "us-en",
        "en",
    )
    monkeypatch.setenv("WEB_SEARCH_REGION", "de-de")
    monkeypatch.setenv("WEB_SEARCH_REGION_FROM_LANG", "0")
    assert resolve_search_region("where to find the latest ollama release")[0] == "de-de"


def test_rewrite_strips_generic_fluff_without_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM ne doit pas être appelé")

    monkeypatch.setattr("input.ollama_chat.ollama_chat", boom)
    assert rewrite_search_query("dernières actualités OpenAI", None) == "OpenAI"


def test_rewrite_rejects_when_anchors_dropped(monkeypatch):
    monkeypatch.setattr(
        "input.ollama_chat.ollama_chat",
        lambda *a, **k: "météo du jour",
    )
    q = rewrite_search_query(
        "Peux-tu me chercher les prévisions Météo-France pour Lyon "
        "ainsi que les vigilances vent pluie orage neige et crues "
        "sur le département du Rhône pour toute la semaine prochaine ?",
        None,
    )
    assert "lyon" in q.casefold()
    assert "météo-france" in q.casefold()
    assert q != "météo du jour"


def test_rewrite_prompt_has_date_and_language(monkeypatch):
    monkeypatch.setenv("SINDIA_NOW", "2032-04-15T08:00:00")
    seen: dict = {}

    def fake(messages, **k):
        seen["sys"] = messages[0]["content"]
        return "plateformes freelance développeur France Belgique Suisse"

    monkeypatch.setattr("input.ollama_chat.ollama_chat", fake)
    q = rewrite_search_query(
        "Où trouver des plateformes freelance dev et aussi des annonces tech "
        "en France Belgique Suisse pour missions longues ?",
        None,
    )
    assert "France" in q and "Belgique" in q
    assert "2032-04-15" in seen["sys"]
    assert "français" in seen["sys"]


def test_wants_web_search_blocks_local():
    assert not wants_web_search("cherche mon fichier budget dans le drive")
    assert wants_web_search("où trouver des alternatives à Notion")
    # Sujet web, pas une donnée locale : « projet » / « facture » seuls ne bloquent pas.
    assert wants_web_search("cherche le projet de loi sur l'immigration")
    assert wants_web_search("dernières actualités facture électronique")
    assert wants_web_search("où trouver des alternatives à Gmail")
    assert not wants_web_search("rappelle-moi mon agenda de demain")
    assert not wants_web_search("cherche dans ma mémoire le budget")
