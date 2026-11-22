"""Tests déclencheurs d'outils : déduction pure, DB, guards."""

from __future__ import annotations

import uuid

from core.tool_triggers import auto_args_for, deduce_tools
from input.parse_guard import correct_intent
from tools.inference_tools import assert_tool_trigger


_GRAPH = {
    "subsets": {("faucon", "oiseau")},
    "instances": {("toucan", "oiseau"), ("pingui", "pingouin")},
    "set_ops": set(), "decls": set(), "pairs": set(),
    "rules": set(), "negatives": set(),
}

_TRIGGERS = {("oiseau", "web_search"), ("pingouin", "mail_list")}


def _uid() -> str:
    return f"trig_{uuid.uuid4().hex[:8]}"


# ------------------------------------------------------------ déduction pure

def test_condition_citee_directement():
    tools = deduce_tools(_GRAPH, _TRIGGERS, "les oiseaux migrent-ils vraiment ?", {})
    assert tools == ["web_search"], tools


def test_pont_par_le_graphe():
    # toucan ∈ oiseau (graphe) → parler de toucan active le déclencheur oiseau
    tools = deduce_tools(_GRAPH, _TRIGGERS, "parle-moi du toucan", {})
    assert tools == ["web_search"], tools


def test_pont_par_inclusion():
    # faucon ⊆ oiseau : le déclencheur oiseau s'active aussi
    tools = deduce_tools(_GRAPH, {("oiseau", "web_search")}, "et le faucon ?", {})
    assert tools == ["web_search"], tools


def test_aucun_declencheur():
    tools = deduce_tools(_GRAPH, _TRIGGERS, "et le chat de la voisine ?", {})
    assert tools == []


def test_sans_declencheurs():
    assert deduce_tools(_GRAPH, set(), "toucan", []) == []


def test_second_declencheur_deduplique():
    tools = deduce_tools(
        _GRAPH,
        {("oiseau", "web_search"), ("oiseau", "recall_memory"), ("pingouin", "mail_list")},
        "toucan et pingouin",
        {},
    )
    assert set(tools) == {"web_search", "recall_memory", "mail_list"}, tools


# ------------------------------------------------------------ args auto

def test_auto_args():
    a = auto_args_for("web_search", "les oiseaux  volent   haut")
    assert a == {"query": "les oiseaux volent haut"}, a
    assert auto_args_for("agenda_list", "quoi") == {}
    # tool à effet → jamais auto
    assert auto_args_for("mail_send", "bonjour") is None
    assert auto_args_for("create_file", "bonjour") is None


# ------------------------------------------------------------ DB

def test_assert_tool_trigger_db():
    uid = _uid()
    r = assert_tool_trigger(uid, "oiseau", "web_search")
    assert r["ok"] and r["condition"] == "oiseau", r

    from core.relations_store import get_tool_triggers
    assert ("oiseau", "web_search") in get_tool_triggers(uid)


def test_assert_tool_trigger_outil_inconnu():
    r = assert_tool_trigger(_uid(), "oiseau", "pas_un_tool")
    assert not r["ok"], r


# ------------------------------------------------------------ guards

def test_guard_trigger_web():
    i, p = correct_intent(
        "quand je parle d'oiseaux, tu peux rechercher sur le web", "CHITCHAT", {}
    )
    assert i == "ASSERT_TOOL_TRIGGER", (i, p)
    assert p["condition"] == "oiseau", p
    assert p["tool_name"] == "web_search", p


def test_guard_trigger_agenda():
    i, p = correct_intent(
        "si je mentionne un rendez-vous, consulte mon agenda", "CHITCHAT", {}
    )
    assert i == "ASSERT_TOOL_TRIGGER", (i, p)
    assert p["tool_name"] == "agenda_list", p


def test_guard_trigger_pas_de_phrase_flag():
    i, _ = correct_intent("les chats sont des mammifères", "ASSERT_SUBSET", {})
    # copule au chat → mémoire Phase 2 (conflit + candidates), pas du graphe direct
    assert i == "REMEMBER"
