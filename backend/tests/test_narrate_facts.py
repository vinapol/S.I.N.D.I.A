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


def test_agenda_passe_par_llm(monkeypatch):
    """Agenda : formulation LLM (pas de gabarit), chiffres vérifiés."""
    spoken = (
        "Cette semaine tu as six rendez-vous. Les Daily se tiennent "
        "le matin à 10 heures du mercredi 25 novembre au lundi 30, "
        "puis mardi 1er décembre Weekly Sales à midi trente."
    )
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(spoken), "modele_test")
    )
    res = {
        "ok": True,
        "count": 6,
        "data": [
            {"summary": "Daily", "start": "2026-11-25T10:00:00+01:00"},
            {"summary": "Daily", "start": "2026-11-30T10:00:00+01:00"},
            {"summary": "Weekly Sales", "start": "2026-12-01T12:30:00+01:00"},
        ],
    }
    out = n.narrate(
        "qu'est-ce que j'ai de prévu cette semaine ?",
        task="agenda_list",
        result=res,
    )
    assert out == spoken
    assert "Mercredi 25 novembre à 10 heures : Daily" not in out
    sanitized = n._sanitize(res)
    assert sanitized["data"][0].get("jour") == "mercredi"
    assert "heure" in sanitized["data"][0]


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
    """web_search est template ; on vérifie le chemin LLM+chiffres sur agenda_list."""
    fidele = (
        "Cette semaine tu as 2 rendez-vous : Daily à dix heures "
        "et Weekly Sales à midi trente."
    )
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(fidele), "modele_test")
    )
    res = {
        "ok": True,
        "count": 2,
        "data": [
            {"summary": "Daily", "start": "2026-11-25T10:00:00+01:00"},
            {"summary": "Weekly Sales", "start": "2026-12-01T12:30:00+01:00"},
        ],
    }
    out = n.narrate(
        "qu'est-ce que j'ai de prévu cette semaine ?",
        task="agenda_list",
        result=res,
    )
    assert out == fidele


def test_chitchat_non_verifie(monkeypatch):
    libre = "Je suis d'accord, à toi de voir — rendez-vous à 15 h."
    monkeypatch.setattr(
        n, "client_for", lambda role: (_StubClient(libre), "modele_test")
    )
    out = n.narrate("on se voit à quelle heure ?", task=None, result=DRIVE_OK)
    assert out == libre


def test_assert_tools_sans_llm(monkeypatch):
    """Une assertion est confirmée par template : le LLM ne vote jamais."""

    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour un tool d'assertion")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate(
        "les penguins sont des mammifères",
        task="assert_subset",
        result={"ok": True, "relation": "subset", "child": "penguin", "parent": "mammifère"},
    )
    assert "penguin" in out and "mammifère" in out
    assert "oiseau" not in out and "pas" not in out


def test_assert_deja_connu(monkeypatch):
    out = n.narrate(
        "les penguins sont des mammifères",
        task="assert_subset",
        result={"ok": True, "child": "penguin", "parent": "mammifère", "already_known": True},
    )
    assert "déjà" in out


def test_create_memory_template(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour create_memory")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate(
        "note que j'ai démenagé à Lyon",
        task="create_memory",
        result={"ok": True, "data": {"content": "habite à Lyon", "id": "f1"}, "conflits": []},
    )
    assert "habite à Lyon" in out
    assert "conflit" not in out

    out2 = n.narrate(
        "note un truc",
        task="create_memory",
        result={"ok": True, "data": {"content": "x", "id": "f2"}, "conflits": ["f1"]},
    )
    assert "conflit" in out2


def test_resolve_conflict_template(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour un tranchage")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate(
        "garde les oiseaux",
        task="resolve_conflict",
        result={
            "ok": True,
            "mode": "garde",
            "gagnant": "les penguins sont des oiseaux",
            "retire": ["les penguins sont des mammifères"],
        },
    )
    assert out.startswith("Tranché")
    assert "oiseaux" in out and "mammifères" in out and "rétracté" in out


def test_template_journal_causal():
    """Le journal causal est narré en template, sans LLM."""
    from input.narrate import _template_reply

    out = _template_reply(
        "journal_causal",
        {
            "data": {
                "regles": [{
                    "metrique": "cpu_pct", "op": ">", "seuil": 5,
                    "action_kind": "evenement",
                    "evenement": "charge detectee sur le serveur",
                    "active": True, "confiance": 0.85,
                }],
                "predictions": [{
                    "contenu": "la ram repassera sous 1 %",
                    "verdict": "FAUSSE",
                }],
                "actions": [],
            }
        },
    )
    assert out and out.startswith("Chaîne causale :")
    assert "cpu_pct > 5" in out and "confiance 0.85" in out
    assert "FAUSSE" in out
    assert _template_reply("journal_causal", {"data": {}}).startswith(
        "Journal causal vide"
    )


def test_deduce_template_no_llm(monkeypatch):
    """Les 4 branches deduce_membership sont déterministes — jamais de LLM."""

    def boom(*a, **k):
        raise AssertionError("client LLM appelé pour deduce_membership")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))

    oui = n.narrate(
        "",
        task="deduce_membership",
        result={
            "ok": True,
            "element": "titi",
            "set_name": "vole",
            "belongs": True,
            "negated": False,
            "via_rules": True,
            "blocked_by_exception": [],
            "proof": {
                "steps": [
                    {"kind": "rule", "detail": "règle oiseau→vole et titi ∈ oiseau"}
                ]
            },
        },
    )
    assert oui.startswith("Oui") and "titi" in oui and "vole" in oui
    assert "règle oiseau→vole" in oui

    neg = n.narrate(
        "",
        task="deduce_membership",
        result={
            "ok": True,
            "element": "pierre",
            "set_name": "mortel",
            "belongs": False,
            "negated": True,
            "blocked_by_exception": [],
            "proof": {},
        },
    )
    assert neg.startswith("Non") and "négation" in neg

    exc = n.narrate(
        "",
        task="deduce_membership",
        result={
            "ok": True,
            "element": "pingu",
            "set_name": "vole",
            "belongs": False,
            "negated": False,
            "blocked_by_exception": [("oiseau", "vole", "pingouin")],
            "proof": {},
        },
    )
    assert exc.startswith("Non") and "pingouin" in exc and "exception" in exc

    indet = n.narrate(
        "",
        task="deduce_membership",
        result={
            "ok": True,
            "element": "zorro",
            "set_name": "vole",
            "belongs": False,
            "negated": False,
            "blocked_by_exception": [],
            "proof": {},
        },
    )
    assert "Je ne peux pas déduire" in indet
