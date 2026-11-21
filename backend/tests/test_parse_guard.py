"""Garde-fous parse — sans LLM."""

from __future__ import annotations

from input.parse_guard import correct_intent, singularize


def test_singularize():
    assert singularize("chats") == "chat"
    assert singularize("mammifères") == "mammifère"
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
    assert intent == "ASSERT_INSTANCE"
    assert p["element"] == "Félix"
    assert p["set_name"] == "chat"


def test_subset_and_deduce_guards():
    _, p1 = correct_intent(
        "les chats sont des mammifères",
        "ASSERT_SUBSET",
        {"child": "chats", "parent": "mammifères"},
    )
    assert p1["child"] == "chat" and p1["parent"] == "mammifère"
    _, p2 = correct_intent(
        "est-ce que Félix est un mammifère ?",
        "DEDUCE",
        {"element": "Félix", "set_name": "mammifère"},
    )
    assert p2["element"] == "Félix" and p2["set_name"] == "mammifère"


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
    assert i1 == "SEARCH_WEB" and "Ollama" in (p1.get("query") or "")
    i2, _ = correct_intent(
        "remplis les relations depuis ce texte",
        "SEARCH_WEB",
        {"query": "x"},
    )
    assert i2 == "FILL_RELATIONS"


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
    assert i == "LIST_FILES"
