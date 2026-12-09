"""CHITCHAT : vrai texte (unwrap fence + consignes prose)."""

from input.chitchat import _TRANSLATOR_RULES, unwrap_chitchat_fence
from input.persona import build_chitchat_prompt
from world.persona_graph import TONE_LINES


def test_unwrap_single_fence():
    raw = "```txt\nBiolevate fait des agents IA pour labs.\n```"
    assert unwrap_chitchat_fence(raw) == "Biolevate fait des agents IA pour labs."


def test_unwrap_leaves_prose():
    prose = "J'ai une douzaine de startups en tête. Dust fait des agents."
    assert unwrap_chitchat_fence(prose) == prose


def test_unwrap_ignores_partial_fence():
    mixed = "Voici ce que je sais :\n```\nnote\n```\net voilà."
    assert unwrap_chitchat_fence(mixed) == mixed


def test_translator_rules_forbid_lists_and_fences():
    low = _TRANSLATOR_RULES.casefold()
    assert "vrai texte" in low or "paragraphe" in low
    assert "puces" in low or "listes" in low
    assert "```" in _TRANSLATOR_RULES or "fence" in low


def test_chitchat_prompt_asks_for_prose():
    prompt = build_chitchat_prompt("moise").casefold()
    assert "vrai texte" in prompt or "prose" in prompt or "paragraphe" in prompt
    assert "puces" in prompt or "fence" in prompt or "inventaire" in prompt


def test_chat_assistant_tone_is_narrative():
    tone = TONE_LINES["chat_assistant"].casefold()
    assert "oral" in tone or "narratif" in tone
    assert "déterministe" not in tone or "inventaire" in tone
