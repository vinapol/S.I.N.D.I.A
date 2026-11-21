"""Narration anti-hallucination : templates déterministes + vérificateur de faits.

Les tools « données » sont narrés en code pur (jamais de LLM). Pour les autres,
la narration LLM passe _verify_facts : tout chiffre absent du JSON du résultat
déclenche un repli déterministe.
"""

from __future__ import annotations

import input.narrate as n


class _StubClient:
    def __init__(self, content: str):
        self._content = content

    @property
    def chat(self):
        return self

    @property
    def completions(self):
        return self

    def create(self, **kw):  # noqa: ARG002
        choice = type("Choice", (), {})()
        choice.message = type("Message", (), {})()
        choice.message.content = self._content
        resp = type("Response", (), {})()
        resp.choices = [choice]
        return resp


DRIVE_OK = {
    "ok": True,
    "count": 2,
    "data": [{"name": "budget", "id": "x1"}, {"name": "notes", "id": "x2"}],
}


def test_templates_drive_sans_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour un tool de données")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate("quels sont mes fichiers ?", task="drive_list", result=DRIVE_OK)
    assert "2 fichiers" in out and "budget" in out


def test_template_sheets_append(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour un tool de données")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    r = {"ok": True, "sheet_id": "s", "updated_rows": 1, "updated_cells": 2, "range": "A3:B3"}
    out = n.narrate("ajoute une ligne", task="sheets_append", result=r)
    assert "1 ligne" in out and "2 cellules" in out


def test_erreur_tool_deterministe(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour une erreur tool")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate("cherche", task="drive_list", result={"ok": False, "error": "403"})
    assert "Échec" in out and "403" in out


def test_verificateur_rejette_chiffre_invente(monkeypatch):
    hallu = "J'ai trouvé 42 résultats, dont 17 documents récents."
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(hallu), "modele_test")
    )
    out = n.narrate("cherche sur le web", task="web_search", result=DRIVE_OK)
    assert "42" not in out and "17" not in out
    assert "2" in out  # repli : le vrai count


def test_style_sec(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour un tool de données")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate("quels sont mes fichiers ?", task="drive_list", result=DRIVE_OK)
    for mot_interdit in ("J'ai trouvé", "bonjour", "merci", "Voici"):
        assert mot_interdit not in out


def test_verificateur_garde_narration_fidele(monkeypatch):
    fidele = "J'ai trouvé 2 résultats pour toi."
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(fidele), "modele_test")
    )
    out = n.narrate("cherche sur le web", task="web_search", result=DRIVE_OK)
    assert out == fidele


def test_chitchat_non_verifie(monkeypatch):
    libre = "Je suis d'accord, à toi de voir — rendez-vous à 15 h."
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(libre), "modele_test")
    )
    out = n.narrate("on se voit à quelle heure ?", task=None, result=DRIVE_OK)
    assert out == libre
