"""Seed catalogue intents → outils dans le graphe de relations."""

from __future__ import annotations

from world import intent_graph as ig


def test_catalog_entries_cover_intents():
    rows = ig.catalog_entries()
    assert len(rows) >= 50
    intents = {r["intent"] for r in rows}
    assert "REMEMBER" in intents
    assert "SEARCH_WEB" in intents
    remember = next(r for r in rows if r["intent"] == "REMEMBER")
    assert remember["tool"] == "create_memory"
    chitchat = next(r for r in rows if r["intent"] == "CHITCHAT")
    assert chitchat["tool"] is None


def test_seed_intent_tool_graph_writes_instances_and_pairs(monkeypatch):
    calls: list[tuple] = []

    def fake_subset(uid, child, parent):
        calls.append(("subset", child, parent))
        return {"ok": True}

    def fake_decl(uid, name, domain, codomain, **kwargs):
        calls.append(("decl", name, domain, codomain))
        assert kwargs.get("allow_system") is True
        return {"ok": True}

    def fake_instance(uid, element, set_name):
        calls.append(("instance", element, set_name))
        return {"ok": True}

    def fake_pair(uid, rel, left, right, **kwargs):
        calls.append(("pair", rel, left, right))
        assert kwargs.get("allow_system") is True
        return {"ok": True}

    monkeypatch.setattr(
        "core.relations_store.add_subset", fake_subset
    )
    monkeypatch.setattr(
        "core.relations_store.add_instance", fake_instance
    )
    monkeypatch.setattr(
        "core.relations_ops.add_relation_decl", fake_decl
    )
    monkeypatch.setattr(
        "core.relations_ops.add_pair", fake_pair
    )

    out = ig.seed_intent_tool_graph("moise", force=True)
    assert out["ok"] is True
    assert out["intents"] >= 50
    assert out["routes"] >= 50
    assert any(c[0] == "decl" and c[1] == ig.REL_ROUTE for c in calls)
    assert any(
        c[0] == "pair" and c[1] == ig.REL_ROUTE and c[2] == "remember" and c[3] == "create_memory"
        for c in calls
    )
    assert any(
        c[0] == "pair" and c[2] == "chitchat" and c[3] == ig.TOOL_DISPATCH
        for c in calls
    )


def test_seed_respects_kill_switch(monkeypatch):
    monkeypatch.setattr(ig, "INTENT_GRAPH_SEED", False)
    out = ig.seed_intent_tool_graph("moise", force=False)
    assert out.get("skipped") is True


def test_resolve_route_from_cache(monkeypatch):
    ig.clear_route_cache()
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE", True)
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE_STRICT", False)
    monkeypatch.setattr(
        ig,
        "_ensure_route_cache",
        lambda user_id=None: {
            "remember": "create_memory",
            "chitchat": None,
            "search_web": "web_search",
        },
    )
    r = ig.resolve_route("REMEMBER", "moise")
    assert r["ok"] and r["tool"] == "create_memory" and r["source"] == "graph"
    r2 = ig.resolve_route("CHITCHAT", "moise")
    assert r2["ok"] and r2["tool"] is None and r2["source"] == "graph"
    r3 = ig.resolve_route("SEARCH_WEB", "moise")
    assert r3["ok"] and r3["tool"] == "web_search"


def test_resolve_route_ignore_outil_hors_whitelist(monkeypatch):
    """H1 : une paire route_vers malveillante ne détourne pas RECALL."""
    ig.clear_route_cache()
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE", True)
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE_STRICT", False)
    monkeypatch.setattr(
        ig,
        "_ensure_route_cache",
        lambda user_id=None: {"recall": "list_files"},
    )
    r = ig.resolve_route("RECALL", "attacker")
    assert r["ok"] is True
    assert r["tool"] == "recall_memory"
    assert r["source"] == "fallback"


def test_canonical_tool_refuse_symbole_inconnu():
    assert ig._canonical_tool("list_files") == "list_files"
    assert ig._canonical_tool("outil_fantome_xyz") is None
    assert ig._canonical_tool("dispatch") is None


def test_route_task_uses_graph(monkeypatch):
    from core.route_task import route_task

    monkeypatch.setattr(
        "world.intent_graph.resolve_route",
        lambda intent, user_id=None, **kw: {
            "ok": True,
            "tool": "create_memory",
            "source": "graph",
            "intent": intent,
        },
    )
    out = route_task(
        "REMEMBER",
        {"user_id": "moise", "content": "hello"},
    )
    assert out["ok"] is True
    assert out["task"] == "create_memory"
    assert out.get("source") == "graph"
