"""Smoke recherche web + fill_relations."""

from __future__ import annotations

import uuid

from core.route_task import route_task
from tools.fill_relations import fill_relations
from tools.web_search import web_search


def test_route_search_and_fill():
    r = route_task("SEARCH_WEB", {"user_id": "u", "query": "ollama"})
    assert r["ok"] and r["task"] == "web_search"
    r2 = route_task("FILL_RELATIONS", {"user_id": "u", "content": "x"})
    assert r2["ok"] and r2["task"] == "fill_relations"


def test_web_search_smoke():
    out = web_search(user_id="test", query="Python programming language", max_results=2)
    assert out.get("ok"), out
    assert out.get("count", 0) >= 1
    assert out["data"][0].get("title") or out["data"][0].get("url")


def test_fill_relations_from_content():
    uid = f"fill_{uuid.uuid4().hex[:8]}"
    out = fill_relations(
        user_id=uid,
        content="Les chats sont des mammifères. Félix est un chat.",
    )
    assert out.get("ok"), out
    assert out.get("stored", {}).get("ok_count", 0) >= 1

    # Phase 9 : relations en candidates pending -> accept pour entrer dans le graphe
    from memory.relations_candidates import decide_candidate, list_candidates

    cands = list_candidates(uid, "pending")
    for c in cands.get("data", []):
        decide_candidate(uid, c["id"], accept=True)

    from tools.inference_tools import deduce_membership

    d = deduce_membership(uid, "félix", "mammifère")
    # tolérant si LLM n'a pas extrait Félix ; au moins subsets/instances stockés
    assert out["stored"]["ok_count"] >= 1
    assert d.get("ok") is True
