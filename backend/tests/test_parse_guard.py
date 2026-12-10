"""Garde-fous parse — sans LLM."""

from __future__ import annotations

from input.parse_guard import correct_intent, singularize


def test_singularize():
    assert singularize("chats") == "chat"
    assert singularize("mammifères") == "mammifere"  # sans accent
    assert singularize("souris") == "souris"  # ...is conservé


def test_remember_guard():
    intent, p = correct_intent(
        "note que je préfère le thé vert",
        "RECALL",
        {"content": None, "query": None},
    )
    assert intent == "REMEMBER"
    assert "thé" in (p.get("content") or "")


def test_instance_guard():
    intent, p = correct_intent(
        "Félix est un chat",
        "ASSERT_INSTANCE",
        {"element": "chat", "set_name": "chat", "parent": "Félix"},
    )
    # copule énoncée au chat → mémoire (conflit + candidates), pas de graphe direct
    assert intent == "REMEMBER"
    assert p["content"] == "Félix est un chat"
    assert p.get("element") is None and p.get("set_name") is None


def test_subset_and_deduce_guards():
    _, p1 = correct_intent(
        "les chats sont des mammifères",
        "ASSERT_SUBSET",
        {"child": "chats", "parent": "mammifères"},
    )
    assert p1["content"] == "les chats sont des mammifères"
    _, p2 = correct_intent(
        "est-ce que Félix est un mammifère ?",
        "DEDUCE",
        {"element": "Félix", "set_name": "mammifère"},
    )
    assert p2["element"] == "Felix" and p2["set_name"] == "mammifere"


def test_question_routes_to_deduce():
    intent, p = correct_intent(
        "le canari est un oiseau ou pas ?",
        "CHITCHAT",
        {},
    )
    assert intent == "DEDUCE"
    assert p["element"] == "canari"
    assert p["set_name"] == "oiseau"


def test_open_question_stays_chitchat():
    intent, _ = correct_intent("quel est un bon sport à essayer ?", "CHITCHAT", {})
    assert intent == "CHITCHAT"


def test_search_and_fill_guards():
    i1, p1 = correct_intent("cherche Ollama news", "CHITCHAT", {})
    assert i1 == "PLANIFY" and p1.get("funneled_from") == "SEARCH_WEB"
    assert "Ollama" in (p1.get("goal") or "")
    i2, p2 = correct_intent(
        "remplis les relations depuis ce texte",
        "SEARCH_WEB",
        {"query": "x"},
    )
    assert i2 == "PLANIFY" and p2.get("funneled_from") == "FILL_RELATIONS"


def test_drive_sheets_guards():
    from input.parse_guard import correct_intent

    def _run(msg, intent):
        out = {k: None for k in ("query", "content", "sheet_id", "values", "range_name")}
        return correct_intent(msg, intent, out)

    i, o = _run("quels sont mes fichiers dans le drive ?", "CHITCHAT")
    assert i == "DRIVE_LIST"
    i, o = _run("cherche budget dans mon drive", "SEARCH_WEB")
    assert i == "DRIVE_LIST" and o["query"] == "budget"
    i, o = _run("lis ma feuille de notes", "CHITCHAT")
    assert i == "SHEETS_READ"
    i, o = _run(
        "liste https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUq12345678-xyz",
        "READ_DOCUMENT",
    )
    assert i == "SHEETS_READ" and o["sheet_id"].startswith("1BxiMVs0")
    i, o = _run(
        "lis https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUq12345678-xyz",
        "READ_PAGE",
    )
    assert i == "SHEETS_READ" and o["sheet_id"].startswith("1BxiMVs0")
    i, o = _run("ajoute dupont, 35 à ma feuille de notes", "CHITCHAT")
    assert i == "SHEETS_APPEND" and o["values"] == [["dupont", "35"]]
    i, o = _run("liste les fichiers du dossier Documents", "LIST_FILES")
    assert i == "PLANIFY" and o.get("funneled_from") == "LIST_FILES"


def test_question_subset_plurielle():
    """« est-ce que les X sont des Y ? » → DEDUCE, jamais une assertion."""
    i, p = correct_intent(
        "est-ce que les gribouis sont des Mammifères ?", "ASSERT_SUBSET", {}
    )
    assert i == "DEDUCE"
    assert p["element"] == "gribouis" and p["set_name"] == "Mammifere"
    assert p.get("child") is None and p.get("parent") is None
    # copule énoncée → mémoire (Phase 2) : conflit + candidates, pas une
    # écriture graphe directe
    i2, p2 = correct_intent("les penguins sont des mammifères", "ASSERT_SUBSET", {})
    assert i2 == "REMEMBER" and p2["content"] == "les penguins sont des mammifères"
    assert p2.get("child") is None and p2.get("parent") is None


def test_pourquoi_route_journal_causal():
    """« pourquoi tu me parles de X ? » → JOURNAL_CAUSAL (chaîne exposée)."""
    # sans filtre d'intent entrant : le garde-fou écrase même un intent
    # mal classé par le LLM (cas réel : fallback « précisez votre requête »)
    for depart in ("CHITCHAT", "RECALL", "DEDUCE", "QUANT_QUERY"):
        i, p = correct_intent("pourquoi tu me parles de charge CPU ?", depart, {})
        assert i == "JOURNAL_CAUSAL"
        assert p.get("content") is None and p.get("query") is None
    # un « pourquoi » sans mention du bot reste ce qu'il était
    i, _ = correct_intent("pourquoi les pingouins ont-ils des ailes ?", "CHITCHAT", {})
    assert i == "CHITCHAT"


def test_deduce_sans_arguments_vers_chitchat():
    """DEDUCE sans element/set_name (énigme LLM) → CHITCHAT."""
    i, p = correct_intent(
        "si tous les A sont B et tous les B sont C, que conclure ?",
        "DEDUCE",
        {},
    )
    assert i == "CHITCHAT"
    assert not (p.get("element") or "")
    assert not (p.get("set_name") or "")

    i2, p2 = correct_intent(
        "est-ce que le canari est un oiseau ?",
        "DEDUCE",
        {"element": "canari", "set_name": "oiseau"},
    )
    assert i2 == "DEDUCE"
    assert p2["element"] and p2["set_name"]


def test_sheet_query_beats_prospect():
    """xlsx + tri/priorité/.md → SHEET_QUERY, pas prospection MCP."""
    msg = (
        "[joint: prospects_freelance.xlsx | id=abc]\n"
        "tri les prospect de ce tableau par priorité et note les plus "
        "prioritaire et leur info dans un fichier .md"
    )
    i, _ = correct_intent(msg, "PROSPECT", {"content": msg})
    assert i == "SHEET_QUERY"

    i2, payload2 = correct_intent(
        "cherche des prospects freelance",
        "CHITCHAT",
        {},
    )
    # Funnel plan : PROSPECT → PLANIFY (auto/HITL via gate)
    assert i2 == "PLANIFY"
    assert payload2.get("funneled_from") == "PROSPECT"
