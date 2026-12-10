"""PowerPoint / code_plan_write ne doivent pas se faire passer pour un livrable."""

from __future__ import annotations

from world.plan_generate import repair_plan_steps
from world.plan_intents import classify_plan_intent, steps_for_intent, WEB_RESEARCH


def test_repair_replaces_code_plan_write_for_powerpoint():
    steps = [
        {
            "kind": "tool",
            "label": "Recherche",
            "action": {
                "type": "tool",
                "name": "web_search",
                "args": {"query": "Ollama"},
            },
        },
        {
            "kind": "code_plan_write",
            "label": "Création PowerPoint",
            "action": {
                "type": "code_plan_write",
                "goal": "Création d'une présentation PowerPoint",
            },
        },
    ]
    out = repair_plan_steps(
        "cherche des infos sur Ollama et note les dans un powerpoint",
        steps,
    )
    types = [
        (s["action"].get("name") or s["action"].get("type"))
        for s in out
    ]
    assert "code_plan_write" not in types
    assert "web_search" in types
    assert "create_file" in types
    assert "create_memory" in types
    path = next(
        s["action"]["args"]["path"]
        for s in out
        if s["action"].get("name") == "create_file"
    )
    assert path.endswith(".md")


def test_web_research_fast_plan_with_notes():
    goal = "cherche des infos sur Ollama et note les dans un powerpoint"
    intent = classify_plan_intent(goal)
    assert intent == WEB_RESEARCH
    steps = steps_for_intent(intent, goal=goal)
    names = [s["action"].get("name") or s["action"].get("type") for s in steps]
    assert names[0] == "web_search"
    assert "create_memory" in names
    assert "create_file" in names
    assert "code_plan_write" not in names
