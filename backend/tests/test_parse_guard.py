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


def test_search_and_fill_guards():
    i1, p1 = correct_intent("cherche Ollama news", "CHITCHAT", {})
    assert i1 == "SEARCH_WEB" and "Ollama" in (p1.get("query") or "")
    i2, _ = correct_intent(
        "remplis les relations depuis ce texte",
        "SEARCH_WEB",
        {"query": "x"},
    )
    assert i2 == "FILL_RELATIONS"
