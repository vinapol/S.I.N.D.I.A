"""Smoke parse LLM — intents symboliques (peut être lent / flaky)."""

from __future__ import annotations

import pytest

from input.parse import parse

CASES = [
    # Copules énoncées → mémoire (Phase 2), jamais écriture graphe directe
    ("les humains sont mortels", "REMEMBER"),
    ("Platon est un humain", "REMEMBER"),
    ("est-ce que Platon est mortel ?", "DEDUCE"),
    ("soit C = A union B", "ASSERT_SET_OP"),
    ("D est l'intersection de A et B", "ASSERT_SET_OP"),
    ("E = A moins B", "ASSERT_SET_OP"),
    ("P est le produit cartésien de A et B", "ASSERT_SET_OP"),
    ("soit R une relation de A vers B", "ASSERT_RELATION"),
    ("Alice est liée à Bob dans R", "ASSERT_PAIR"),
    ("(Alice, Bob) est dans R ?", "DEDUCE_PAIR"),
    ("note que je préfère le thé vert", "REMEMBER"),
    ("salut ça va ?", "CHITCHAT"),
]


@pytest.mark.parametrize("message,intent", CASES)
def test_parse_intent(message: str, intent: str):
    out = parse(message, user_id="test_parse")
    assert out.get("ok"), out
    assert out["intent"] == intent, out
