"""Seuils : le monde Python et clingo répondent pareil."""

from __future__ import annotations

import pytest

from core.compare import holds_number, holds_number_clingo
from world.monde import Atom, assemble

_CASES = [
    (30, "gt", 20, None, True),
    (20, "gt", 20, None, False),
    (20, "ge", 20, None, True),
    (19, "lt", 20, None, True),
    (20, "le", 20, None, True),
    (21, "le", 20, None, False),
    (20, "eq", 20, None, True),
    (21, "ne", 20, None, True),
    (20, "ne", 20, None, False),
    (35, "range", 20, 80, True),
    (20, "range", 20, 80, True),
    (80, "range", 20, 80, True),
    (19, "range", 20, 80, False),
    (81, "range", 20, 80, False),
]


@pytest.mark.parametrize("obs,op,value,high,expected", _CASES)
def test_python_and_clingo_agree(obs, op, value, high, expected):
    assert holds_number(obs, op, value, high) is expected
    assert holds_number_clingo(obs, op, value, high) is expected


def test_battery_threshold_on_the_world():
    monde = assemble(
        digital={
            "slots": {
                "machine.battery_pct": {
                    "id": "machine.battery_pct",
                    "value": 35,
                    "confidence": 1,
                }
            }
        }
    )
    assert monde.holds(
        Atom("digital", "slot", ("machine.battery_pct",), "20", cmp="gt")
    )
    assert not monde.holds(
        Atom("digital", "slot", ("machine.battery_pct",), "40", cmp="gt")
    )
    assert monde.holds(
        Atom("digital", "slot", ("machine.battery_pct",), "20", cmp="range", high="80")
    )
    assert monde.holds(
        Atom("digital", "slot", ("machine.battery_pct",), "35", cmp="eq")
    )
    assert not monde.holds(
        Atom("digital", "slot", ("machine.battery_pct",), "35", cmp="ne")
    )
