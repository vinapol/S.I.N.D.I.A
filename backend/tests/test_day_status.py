"""DAY_STATUS — liste objectifs + plans HITL sans LLM."""

from __future__ import annotations

from input.parse import parse
from input.parse_guard import fast_path
from world.day_status import format_day_status


def test_fast_path_list_objectifs_hitl():
    hit = fast_path("Liste moi nos objectifs et les plans HITL")
    assert hit is not None
    assert hit[0] == "DAY_STATUS"


def test_parse_invented_intent_rescued():
    """Si le LLM invente list_objectives_… → rescue via fast_path."""
    out = parse("Liste moi nos objectifs et les plans HITL", "moise")
    assert out.get("ok") is True
    assert out.get("intent") == "DAY_STATUS"


def test_format_day_status_readable():
    text = format_day_status("moise")
    assert "Objectifs" in text
    assert "HITL" in text
