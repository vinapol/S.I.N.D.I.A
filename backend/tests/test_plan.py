"""Tests du planificateur déterministe (plan_next) et de son exécution (dispatch)."""

from __future__ import annotations

import pytest

import core.dispatch as d
from core.plan_next import plan_next


# ---------------------------------------------------------------- plan_next pur


def test_deduce_miss_plans_recall():
    out = plan_next(
        "deduce_membership",
        {"ok": True, "belongs": False, "element": "napoleon", "set_name": "empereur"},
    )
    assert out == [
        {"task": "recall_memory", "args": {"query": "napoleon empereur"}}
    ]


def test_deduce_pair_miss_plans_recall():
    out = plan_next(
        "deduce_pair",
        {"ok": True, "belongs": False, "rel_name": "règne", "left_el": "napoleon", "right_el": "france"},
    )
    assert out and out[0]["task"] == "recall_memory"


def test_deduce_hit_plans_nothing():
    out = plan_next("deduce_membership", {"ok": True, "belongs": True})
    assert out == []


def test_failure_plans_nothing():
    assert plan_next("deduce_membership", {"ok": False, "belongs": False}) == []
    assert plan_next("assert_instance", {"ok": True}) == []


# ------------------------------------------------------- routage guidé graphe


@pytest.fixture()
def fake_env(monkeypatch):
    """dispatch sans DB ni LLM : tools, graphe et narration simulés."""
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "voix de test"
    )
    monkeypatch.setattr(
        d,
        "derive_graph",
        lambda user_id, cap=15, new_only=True: {
            "ok": True,
            "new_subsets": [],
            "new_instances": [],
            "new_pairs": [],
            "subsets": [["chat", "mammifère"]],
            "instances": [["félix", "mammifère"]],
            "pairs": [],
        },
    )

    calls: list[str] = []

    def recorded(name):
        calls.append(name)
        return name

    def fake_get_tool(name):
        if name == "deduce_membership":
            return lambda **kw: (
                recorded(name),
                {
                    "ok": True,
                    "belongs": False,
                    "element": kw.get("element"),
                    "set_name": kw.get("set_name"),
                },
            )[1]
        if name == "recall_memory":
            return lambda **kw: (
                recorded(name),
                {
                    "ok": True,
                    "mode": "sql",
                    "data": [{"id": 1, "content": "Napoléon a été empereur des Français"}],
                },
            )[1]
        if name in {"assert_instance", "assert_subset"}:
            return lambda **kw: (
                recorded(name),
                {"ok": True, **kw},
            )[1]
        raise AssertionError(f"tool inattendu dans le test : {name}")

    monkeypatch.setattr(d, "get_tool", fake_get_tool)
    return calls


def test_already_known_skips_write(fake_env):
    out = d.dispatch(
        "ASSERT_INSTANCE",
        {"element": "Félix", "set_name": " mammifère", "user_id": "moise"},
        "Félix est un mammifère",
    )
    assert out["already_known"] is True
    assert out["ok"] is True
    assert out["element"] == "felix"  # symboles normalisés (sans accents)
    assert fake_env == []  # aucun tool exécuté


def test_already_known_subset(fake_env):
    out = d.dispatch(
        "ASSERT_SUBSET",
        {"child": "chats", "parent": "Mammifères", "user_id": "moise"},
        "les chats sont des mammifères",
    )
    assert out["already_known"] is True
    assert (out["child"], out["parent"]) == ("chat", "mammifere")
    assert fake_env == []


def test_new_assertion_still_writes(fake_env):
    fake_env_orig = fake_env  # noqa: F841

    out = d.dispatch(
        "ASSERT_INSTANCE",
        {"element": "rex", "set_name": "chien", "user_id": "moise"},
        "Rex est un chien",
    )
    # rex ∉ graphe dérivé → tool exécuté normalement (pas de marqueur)
    assert not out.get("already_known")
    assert "assert_instance" in fake_env


# ----------------------------------------------------- chaîne d'outils (deduce)


def test_deduce_miss_chains_recall(fake_env):
    out = d.dispatch(
        "DEDUCE",
        {"element": "napoleon", "set_name": "empereur", "user_id": "moise"},
        "est-ce que Napoléon est un empereur ?",
    )
    assert fake_env[0] == "deduce_membership"
    assert fake_env[1] == "recall_memory"
    chain = out["chain"]
    assert chain and chain[0]["tool"] == "recall_memory"
    assert chain[0]["ok"] is True
    assert "Napoléon" in (chain[0]["hits"] or [""])[0]
    assert out["reply"] == "voix de test"


def test_fallback_hits_filtered_by_tokens(monkeypatch):
    """Fallback recall large : seuls les faits partageant un token restent."""
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "voix de test"
    )
    monkeypatch.setattr(d, "derive_graph", lambda *a, **k: {"ok": False})

    def fake_get_tool(name):
        if name == "deduce_membership":
            return lambda **kw: {
                "ok": True, "belongs": False,
                "element": kw.get("element"), "set_name": kw.get("set_name"),
            }
        if name == "recall_memory":
            return lambda query=None, **kw: (
                {"ok": True, "data": []}
                if query
                else {
                    "ok": True,
                    "data": [
                        {"id": 1, "content": "Napoléon a été empereur des Français"},
                        {"id": 2, "content": "Je m'appelle Moïse"},
                        {"id": 3, "content": "joue au basket"},
                    ],
                }
            )
        raise AssertionError(name)

    monkeypatch.setattr(d, "get_tool", fake_get_tool)

    out = d.dispatch(
        "DEDUCE",
        {"element": "napoleon", "set_name": "empereur", "user_id": "moise"},
        "est-ce que Napoléon est un empereur ?",
    )
    entry = out["chain"][0]
    assert entry["fallback"] is True
    assert entry["hits"] == ["Napoléon a été empereur des Français"]


def test_deduce_hit_known_symbol_no_chain(monkeypatch):
    """DEDUCE avec belongs=True : aucune étape chaînée."""
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "voix de test"
    )
    monkeypatch.setattr(
        d, "derive_graph", lambda *a, **k: {"ok": False}
    )

    called: list[str] = []

    def fake_get_tool(name):
        called.append(name)
        if name == "deduce_membership":
            return lambda **kw: {
                "ok": True,
                "belongs": True,
                "element": kw.get("element"),
                "set_name": kw.get("set_name"),
            }
        raise AssertionError(name)

    monkeypatch.setattr(d, "get_tool", fake_get_tool)

    out = d.dispatch(
        "DEDUCE",
        {"element": "felix", "set_name": "mammifère", "user_id": "moise"},
        "felix est-il un mammifère ?",
    )
    assert called == ["deduce_membership"]
    assert "chain" not in out
    assert out["belongs"] is True


# ------------------------------------------------------- RECALL : graphe + bruit


def _recall_mocks(monkeypatch, wide_rows, graph=None):
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "voix de test"
    )
    if graph is None:
        monkeypatch.setattr(d, "derive_graph", lambda *a, **k: {"ok": False})
        monkeypatch.setattr(
            "world.graph_prior.recall_lines",
            lambda *a, **k: [],
            raising=False,
        )
    else:
        monkeypatch.setattr(
            d,
            "derive_graph",
            lambda *a, **k: {
                "ok": True,
                "new_subsets": [], "new_instances": [], "new_pairs": [],
                "subsets": [], "instances": graph[0], "pairs": [],
            },
        )
        # dispatch._graph_context lit recall_lines (pas derive_graph)
        lines = [
            {"content": f"{el} est un(e) {ens}", "source": "graphe"}
            for el, ens in (graph[0] or [])
        ]
        monkeypatch.setattr(
            "world.graph_prior.recall_lines",
            lambda *a, **k: lines,
            raising=False,
        )

    def fake_get_tool(name):
        assert name == "recall_memory"
        return lambda query=None, **kw: (
            {"ok": True, "data": []}
            if query
            else {"ok": True, "data": wide_rows}
        )

    monkeypatch.setattr(d, "get_tool", fake_get_tool)


def test_recall_specific_filters_wide_fallback(monkeypatch):
    """RECALL ciblé sans hit : fallback large épuré (pas de faits génériques)."""
    _recall_mocks(
        monkeypatch,
        wide_rows=[
            {"id": 1, "content": "Je m'appelle Moïse"},
            {"id": 2, "content": "joue au basket"},
            {"id": 3, "content": "Napoléon a été empereur des Français"},
        ],
    )
    out = d.dispatch(
        "RECALL",
        {"query": "napoleon empereur", "user_id": "moise"},
        "que sais-tu de Napoléon ?",
    )
    contents = [r["content"] for r in out.get("data") or []]
    assert contents == ["Napoléon a été empereur des Français"]


def test_broad_recall_keeps_all(monkeypatch):
    """Recall flou (« rappelle-moi ») : le fallback large reste intact."""
    _recall_mocks(
        monkeypatch,
        wide_rows=[
            {"id": 1, "content": "Je m'appelle Moïse"},
            {"id": 2, "content": "joue au basket"},
        ],
    )
    out = d.dispatch(
        "RECALL",
        {"query": "rappelle-moi tout", "user_id": "moise"},
        "rappelle-moi tout",
    )
    contents = [r["content"] for r in out.get("data") or []]
    assert "Je m'appelle Moïse" in contents


def test_recall_includes_graph_facts(monkeypatch):
    """RECALL : les relations du graphe pertinentes complètent la mémoire."""
    _recall_mocks(
        monkeypatch,
        wide_rows=[],
        graph=([[ "platon", "personnalité" ], ["épicure", "antiquité"]],),
    )
    out = d.dispatch(
        "RECALL",
        {"query": "personnalités antiques", "user_id": "moise"},
        "tu connais des personnalités antiques?",
    )
    contents = " | ".join(r["content"] for r in out.get("data") or [])
    assert "platon est un(e) personnalité" in contents
    assert "source-graphe" not in contents  # champ retiré à la narration
