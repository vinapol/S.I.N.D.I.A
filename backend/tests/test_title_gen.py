"""Titres de conversation : repli + nettoyage (sans LLM)."""

from session.title_gen import _clean, fallback_title, generate_conversation_title


def test_fallback_title_truncates():
    assert fallback_title("") == "Nouvelle conversation"
    assert fallback_title("  hello\nworld  ") == "hello"
    long = "x" * 100
    out = fallback_title(long)
    assert out.endswith("…") and len(out) <= 72


def test_fallback_explore_memorise_pas_durl():
    msg = (
        "explore https://vinapol.github.io/site-offre/ et mémorise, "
        "ce sont les offres de développement"
    )
    out = fallback_title(msg)
    assert "https://" not in out
    assert "mémoris" in out.casefold() or "Memoris" in out
    assert "site" in out.casefold() or "offre" in out.casefold()


def test_fallback_prospection_site():
    msg = (
        "je dois écrire un mail de prospection pour un site personnalisées "
        "à teckvinapol@gmail.com, tu peux en écrire un?"
    )
    out = fallback_title(msg)
    assert "@" not in out
    assert "https://" not in out
    assert "site" in out.casefold() or "prospection" in out.casefold()


def test_clean_strips_wrappers():
    assert _clean('  "Prospection mail"  ') == "Prospection mail"
    assert _clean("Titre : Relance client") == "Relance client"
    assert _clean("« Agenda demain »") == "Agenda demain"
    assert "https://" not in _clean("Titre : voir https://x.com/y")


def test_generate_falls_back_when_llm_down(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("down")

    monkeypatch.setattr("input.models.client_for", boom)
    out = generate_conversation_title("envoie un mail à bob")
    assert "mail" in out.casefold()
    explore = generate_conversation_title(
        "explore https://vinapol.github.io/site-offre/ et mémorise"
    )
    assert "https://" not in explore
    assert "mémoris" in explore.casefold()
