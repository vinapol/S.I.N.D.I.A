"""Exécution plan : placeholders web_search / read_page + URLs graphe."""

from __future__ import annotations

from world import plan as wp


def test_has_unresolved_placeholder():
    assert wp._has_unresolved_placeholder("site web de {startup}")
    assert wp._has_unresolved_placeholder("{url_du_site}")
    assert wp._has_unresolved_placeholder("[nom_startup] : résumé")
    assert wp._has_unresolved_placeholder({"query": "voir {url}"})
    assert not wp._has_unresolved_placeholder("dydu site officiel")
    assert not wp._has_unresolved_placeholder("https://www.dydu.ai/")
    assert not wp._has_unresolved_placeholder({"query": "dust plateforme"})


def test_web_search_placeholder_skipped_when_graph_urls(monkeypatch):
    calls: list[str] = []

    def fake_exec(user_id, action, ctx=None):
        name = (action or {}).get("name")
        calls.append(str(name))
        if name == "read_page":
            url = ((action or {}).get("args") or {}).get("url")
            return {
                "ok": True,
                "url": url,
                "title": "Dust",
                "data": [{"text": "Plateforme agents IA", "url": url, "title": "Dust"}],
            }
        if name == "create_memory":
            return {"ok": True, "data": {"id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}}
        raise AssertionError(f"outil inattendu: {name}")

    monkeypatch.setattr(
        "world.workflow_graph._execute_action",
        fake_exec,
    )
    monkeypatch.setattr(
        "world.plan.get_graph" if False else "core.relations_store.get_graph",
        lambda _uid: {
            "instances": {("dust", "startup"), ("dydu", "startup")},
            "pairs": {
                ("a pour site web", "dust", "https://dust.tt/"),
                ("a pour site web", "dydu", "https://www.dydu.ai/"),
            },
            "subsets": set(),
            "rules": set(),
            "negatives": set(),
        },
    )

    steps = [
        {
            "kind": "tool",
            "label": "Recherche sites",
            "action": {
                "type": "tool",
                "name": "web_search",
                "args": {"query": "site web de {startup}"},
            },
        },
        {
            "kind": "tool",
            "label": "Lire pages",
            "action": {
                "type": "tool",
                "name": "read_page",
                "args": {"url": "{url_du_site}"},
            },
        },
        {
            "kind": "tool",
            "label": "Souvenir",
            "action": {
                "type": "tool",
                "name": "create_memory",
                "args": {"content": "Résumé des produits des startups"},
            },
        },
    ]
    out = wp._execute_accepted_steps("moise", "plan-test", steps)
    assert out and out.get("ok")
    actions = out.get("actions") or []
    search = next(a for a in actions if a.get("name") == "web_search")
    assert search.get("ok") is True
    assert search.get("skipped") is True or (search.get("detail") or {}).get(
        "reason"
    ) == "graph_urls"
    assert "web_search" not in calls  # jamais appelé Serper
    assert calls.count("read_page") == 2
    assert "create_memory" in calls
    read = next(a for a in actions if a.get("name") == "read_page")
    assert read.get("ok") is True
    assert int((read.get("detail") or {}).get("count") or 0) == 2


def test_system_prompt_forbids_placeholders():
    from world.plan_generate import SYSTEM_PROMPT

    assert "{startup}" in SYSTEM_PROMPT or "placeholders" in SYSTEM_PROMPT.casefold()
    assert "Interdit" in SYSTEM_PROMPT
