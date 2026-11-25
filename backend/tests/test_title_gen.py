"""Titres de conversation : repli + nettoyage (sans LLM)."""

from session.title_gen import _clean, fallback_title, generate_conversation_title


def test_fallback_title_truncates():
    assert fallback_title("") == "Nouvelle conversation"
    assert fallback_title("  hello\nworld  ") == "hello"
    long = "x" * 100
    out = fallback_title(long)
    assert out.endswith("…") and len(out) <= 72


def test_clean_strips_wrappers():
    assert _clean('  "Prospection mail"  ') == "Prospection mail"
    assert _clean("Titre : Relance client") == "Relance client"
    assert _clean("« Agenda demain »") == "Agenda demain"


def test_generate_falls_back_when_llm_down(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("down")

    monkeypatch.setattr("input.models.client_for", boom)
    assert generate_conversation_title("envoie un mail à bob") == "envoie un mail à bob"
