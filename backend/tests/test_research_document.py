"""research_and_document — web_search → XML sourcé → create_structured_document."""

from __future__ import annotations

from documents.structured import validate_document_xml
from input.parse_guard import correct_intent, fast_path
from tools import registry
from tools.research_document import (
    build_research_xml,
    detect_research_doc_type,
    extract_research_query,
    research_and_document,
)


def test_registry_and_sets():
    from core import sets

    assert "research_and_document" in registry.TOOL_FUNCS
    assert registry.TOOL_FUNCS["research_and_document"].__name__ == (
        "research_and_document"
    )
    assert "RESEARCH_AND_DOCUMENT" in sets.INTENTS
    assert sets.ROUTE["RESEARCH_AND_DOCUMENT"] == "research_and_document"
    assert "user_id" in sets.REQUEST_TYPES["research_and_document"]
    # query optionnel (content suffit) — hors req strict
    assert "query" not in sets.REQUEST_TYPES["research_and_document"]


def test_extract_and_detect_types():
    assert "Ollama" in extract_research_query(
        "fais une note de recherche sur Ollama embeddings"
    )
    assert detect_research_doc_type("brief concurrent sur Notion") == "brief"
    assert detect_research_doc_type("veille documentée IA") == "research-notes"
    assert detect_research_doc_type("rapport de recherche marché") == "report"


def test_build_xml_includes_urls():
    xml = build_research_xml(
        query="Ollama",
        hits=[
            {
                "title": "Ollama",
                "url": "https://ollama.com",
                "snippet": "Run LLMs locally",
            }
        ],
        doc_type="research-notes",
        title="Recherche — Ollama",
    )
    check = validate_document_xml(xml)
    assert check["ok"] is True
    assert check["type"] == "research-notes"
    assert "https://ollama.com" in xml
    assert "Run LLMs locally" in xml or "Ollama" in xml


def test_build_brief_has_sources_section():
    xml = build_research_xml(
        query="Notion vs Obsidian",
        hits=[{"title": "Compare", "url": "https://example.com/cmp", "snippet": "x"}],
        doc_type="brief",
    )
    check = validate_document_xml(xml)
    assert check["ok"] is True
    assert check["type"] == "brief"
    assert 'id="sources"' in xml
    assert "https://example.com/cmp" in xml


def test_research_and_document_monkeypatch(monkeypatch):
    saved = []

    def fake_search(user_id, query, max_results=None, content=None, skip_rewrite=False):
        return {
            "ok": True,
            "query": query,
            "provider": "fake",
            "data": [
                {
                    "title": "Doc A",
                    "url": "https://a.example/x",
                    "snippet": "Alpha snippet",
                },
                {
                    "title": "Doc B",
                    "url": "https://b.example/y",
                    "snippet": "Beta snippet",
                },
            ],
        }

    def fake_read(user_id, url, max_chars=None):
        return {
            "ok": True,
            "data": [
                {
                    "title": "Page",
                    "url": url,
                    "text": f"Texte long de {url} avec détails utiles.",
                }
            ],
        }

    def fake_save(**kwargs):
        saved.append(kwargs)
        xml = kwargs.get("xml") or ""
        return {
            "ok": True,
            "type": kwargs.get("doc_type") or "research-notes",
            "title": kwargs.get("title") or "t",
            "saved": [{"format": "md", "document_id": "d1", "filename": "t.md"}],
            "xml_source": {"format": "xml-source", "xml": xml},
            "reply": "ok doc",
        }

    out = research_and_document(
        user_id="moise",
        query="Ollama",
        content="fais une note de recherche sur Ollama",
        formats="md",
        max_sources=2,
        read_pages=True,
        search_fn=fake_search,
        read_fn=fake_read,
        save_fn=fake_save,
    )
    assert out["ok"] is True
    assert out["sources_count"] == 2
    assert out["pages_read"]
    assert "https://a.example/x" in (out.get("xml") or "")
    assert saved and "md" in (saved[0].get("formats") or "md")


def test_research_without_read_pages():
    out = research_and_document(
        user_id="moise",
        query="Brave Search",
        read_pages=False,
        search_fn=lambda *a, **k: {
            "ok": True,
            "query": "Brave Search",
            "data": [
                {
                    "title": "Brave",
                    "url": "https://brave.com",
                    "snippet": "privacy search",
                }
            ],
        },
        save_fn=lambda **kw: {
            "ok": True,
            "type": "research-notes",
            "title": "t",
            "saved": [{"format": "md"}],
            "xml_source": {"xml": kw.get("xml")},
            "reply": "saved",
        },
    )
    assert out["ok"] is True
    assert out["pages_read"] == []
    assert "privacy search" in (out.get("xml") or "")


def test_research_hitl_pending_reply():
    """Quand create_structured_document renvoie hitl_pending, reply HITL."""
    out = research_and_document(
        user_id="moise",
        query="Ollama",
        read_pages=False,
        search_fn=lambda *a, **k: {
            "ok": True,
            "query": "Ollama",
            "data": [
                {
                    "title": "Ollama",
                    "url": "https://ollama.com",
                    "snippet": "local LLM",
                }
            ],
        },
        save_fn=lambda **kw: {
            "ok": True,
            "hitl_pending": True,
            "plan_id": "plan-r1",
            "type": "research-notes",
            "title": "Note Ollama",
            "saved": [],
            "xml_source": {"xml": kw.get("xml")},
            "reply": "Plan HITL créé, valide dans Suivi→Plans/Outils.",
        },
    )
    assert out["ok"] is True
    assert out.get("hitl_pending") is True
    assert out.get("plan_id") == "plan-r1"
    assert out.get("saved") == []
    assert "Suivi→Plans" in (out.get("reply") or "")


def test_fast_path_note_de_recherche():
    intent, payload = fast_path("fais une note de recherche sur Ollama embeddings")
    assert intent == "RESEARCH_AND_DOCUMENT"
    assert payload.get("formats") == "md"
    assert "Ollama" in (payload.get("query") or "")


def test_fast_path_brief_concurrent():
    intent, payload = fast_path("brief concurrent sur Notion AI")
    assert intent == "RESEARCH_AND_DOCUMENT"
    assert payload.get("doc_type") == "brief"


def test_fast_path_veille_documentee():
    intent, payload = fast_path("veille documentée sur agents LLM")
    assert intent == "RESEARCH_AND_DOCUMENT"


def test_correct_intent_overrides_search_web():
    intent, payload = correct_intent(
        "recherche et documente Tavily vs Brave",
        "SEARCH_WEB",
        {"query": "Tavily vs Brave"},
    )
    assert intent == "RESEARCH_AND_DOCUMENT"
    assert payload.get("query")


def test_plain_search_still_search_web():
    intent, payload = fast_path("cherche les dernières news sur Ollama")
    assert intent == "SEARCH_WEB"


def test_research_empty_search_clear_message():
    out = research_and_document(
        user_id="moise",
        query="Ollama LM Studio GPT4All",
        content="note de recherche sur assistants IA open-source locaux",
        read_pages=False,
        search_fn=lambda *a, **k: {
            "ok": True,
            "query": "Ollama LM Studio GPT4All",
            "empty": True,
            "data": [],
            "count": 0,
        },
    )
    assert out["ok"] is False
    assert out.get("can_retry") is True
    assert out.get("can_offline") is True
    assert "allow_offline" in (out.get("error") or "").lower() or "hors-ligne" in (
        out.get("reply") or ""
    ).lower() or "offline" in (out.get("error") or "").lower()


def test_research_allow_offline_creates_doc():
    saved = []

    def fake_save(**kwargs):
        saved.append(kwargs)
        return {
            "ok": True,
            "type": kwargs.get("doc_type") or "research-notes",
            "title": kwargs.get("title") or "t",
            "saved": [{"format": "md", "document_id": "d-off"}],
            "xml_source": {"xml": kwargs.get("xml")},
            "reply": "ok",
        }

    out = research_and_document(
        user_id="moise",
        query="Ollama LM Studio",
        content="note de recherche sur Ollama LM Studio",
        read_pages=False,
        allow_offline=True,
        search_fn=lambda *a, **k: {
            "ok": True,
            "empty": True,
            "query": "Ollama LM Studio",
            "data": [],
        },
        save_fn=fake_save,
    )
    assert out["ok"] is True
    assert out.get("offline") is True
    assert out["sources_count"] == 0
    assert saved
    assert "Aucune source web" in (saved[0].get("xml") or "")
