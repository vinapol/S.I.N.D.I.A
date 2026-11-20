"""Smoke tools assert/deduce sur user isolé (Postgres)."""

from __future__ import annotations

import uuid

from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_set_op,
    assert_subset,
    deduce_membership,
    deduce_pair,
)

UID = f"test_smoke_{uuid.uuid4().hex[:8]}"


def test_pipeline_assert_then_deduce():
    assert assert_subset(UID, "humain", "mortel")["ok"]
    assert assert_instance(UID, "platon", "humain")["ok"]
    assert assert_instance(UID, "x", "A")["ok"]
    assert assert_instance(UID, "y", "B")["ok"]
    assert assert_set_op(UID, "C", "union", "A", "B")["ok"]
    assert assert_set_op(UID, "P", "product", "A", "B")["ok"]
    assert assert_relation(UID, "R", "A", "B")["ok"]
    assert assert_pair(UID, "R", "x", "y")["ok"]

    d1 = deduce_membership(UID, "platon", "mortel")
    assert d1["ok"] and d1["belongs"] is True

    d2 = deduce_membership(UID, "x", "C")
    assert d2["ok"] and d2["belongs"] is True

    d3 = deduce_membership(UID, "(x,y)", "P")
    assert d3["ok"] and d3["belongs"] is True

    d4 = deduce_pair(UID, "R", "x", "y")
    assert d4["ok"] and d4["belongs"] is True

    d5 = deduce_membership(UID, "platon", "pierre")
    assert d5["ok"] and d5["belongs"] is False
