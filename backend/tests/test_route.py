"""Routage déterministe intent → tool + check args."""

from __future__ import annotations

from core.route_task import route_task
from core.sets import INTENTS, ROUTE, TOOLS
from tools.registry import TOOL_FUNCS


def test_every_intent_routed():
    assert set(ROUTE) == set(INTENTS)


def test_routed_tools_registered():
    for tool in ROUTE.values():
        if tool is None:
            continue
        assert tool in TOOLS
        assert tool in TOOL_FUNCS


def test_missing_args_rejected():
    r = route_task("ASSERT_SUBSET", {"user_id": "u"})
    assert r["ok"] is False
    assert "Missing" in r["message"]


def test_assert_set_op_ok():
    r = route_task(
        "ASSERT_SET_OP",
        {
            "user_id": "u",
            "result": "C",
            "op": "union",
            "left": "A",
            "right": "B",
        },
    )
    assert r["ok"] and r["task"] == "assert_set_op"
