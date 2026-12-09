"""Tests déclencheurs d'outils : déduction pure, DB, guards (liste locale)."""

from __future__ import annotations

import uuid

from core.tool_triggers import auto_args_for, deduce_tools, is_triggerable_tool
from input.parse_guard import correct_intent
from tools.inference_tools import assert_tool_trigger


_GRAPH = {
    "subsets": {("faucon", "oiseau")},
    "instances": {("toucan", "oiseau"), ("pingui", "pingouin")},
    "set_ops": set(), "decls": set(), "pairs": set(),
    "rules": set(), "negatives": set(),
}

_TRIGGERS = {("oiseau", "recall_memory"), ("pingouin", "agenda_list")}


def _uid() -> str:
    return f"trig_{uuid.uuid4().hex[:8]}"


# ------------------------------------------------------------ déduction pure

def test_condition_citee_directement():
    tools = deduce_tools(_GRAPH, _TRIGGERS, "les oiseaux migrent-ils vraiment ?", {})
    assert tools == ["recall_memory"], tools


def test_pont_par_le_graphe():
    tools = deduce_tools(_GRAPH, _TRIGGERS, "parle-moi du toucan", {})
    assert tools == ["recall_memory"], tools


def test_pont_par_inclusion():
    tools = deduce_tools(_GRAPH, {("oiseau", "recall_memory")}, "et le faucon ?", {})
    assert tools == ["recall_memory"], tools


def test_aucun_declencheur():
    tools = deduce_tools(_GRAPH, _TRIGGERS, "et le chat de la voisine ?", {})
    assert tools == []


def test_sans_declencheurs():
    assert deduce_tools(_GRAPH, set(), "toucan", []) == []


def test_second_declencheur_deduplique():
    tools = deduce_tools(
        _GRAPH,
        {("oiseau", "recall_memory"), ("oiseau", "system_stats"), ("pingouin", "agenda_list")},
        "toucan et pingouin",
        {},
    )
    assert set(tools) == {"recall_memory", "system_stats", "agenda_list"}, tools


def test_web_search_not_triggerable():
    assert not is_triggerable_tool("web_search")
    tools = deduce_tools(_GRAPH, {("oiseau", "web_search")}, "toucan", {})
    assert tools == []


# ------------------------------------------------------------ args auto

def test_auto_args():
    a = auto_args_for("recall_memory", "les oiseaux  volent   haut")
    assert a == {"query": "les oiseaux volent haut"}, a
    assert auto_args_for("agenda_list", "quoi") == {}
    assert auto_args_for("system_stats", "quoi") == {}
    # hors liste locale → jamais auto
    assert auto_args_for("web_search", "les oiseaux") is None
    assert auto_args_for("mail_send", "bonjour") is None
    assert auto_args_for("create_file", "bonjour") is None


# ------------------------------------------------------------ DB

def test_assert_tool_trigger_db():
    uid = _uid()
    r = assert_tool_trigger(uid, "oiseau", "recall_memory")
    assert r["ok"] and r["condition"] == "oiseau", r

    from core.relations_store import get_tool_triggers
    assert ("oiseau", "recall_memory") in get_tool_triggers(uid)


def test_assert_tool_trigger_outil_inconnu():
    r = assert_tool_trigger(_uid(), "oiseau", "pas_un_tool")
    assert not r["ok"], r


def test_assert_tool_trigger_web_search_refused():
    r = assert_tool_trigger(_uid(), "oiseau", "web_search")
    assert not r["ok"]
    assert r.get("code") == "tool_trigger_forbidden"


# ------------------------------------------------------------ guards

def test_guard_trigger_agenda():
    i, p = correct_intent(
        "si je mentionne un rendez-vous, consulte mon agenda", "CHITCHAT", {}
    )
    assert i == "ASSERT_TOOL_TRIGGER", (i, p)
    assert p["tool_name"] == "agenda_list", p


def test_guard_trigger_web_ignored():
    """M9 : phrase web ne crée plus de déclencheur (liste locale seulement)."""
    from input.parse_guard import fast_path

    fp = fast_path("quand je parle d'oiseaux, cherche sur le web")
    assert fp is None or fp[0] != "ASSERT_TOOL_TRIGGER"


def test_guard_trigger_pas_de_phrase_flag():
    i, _ = correct_intent("les chats sont des mammifères", "ASSERT_SUBSET", {})
    # copule au chat → mémoire Phase 2 (conflit + candidates), pas du graphe direct
    assert i == "REMEMBER"
