"""Tests purs du moteur infer_all — sans DB ni LLM."""

from __future__ import annotations

from core.infer import infer_all
from core.infer_symbols import pair_symbol


def test_subset_transitive_and_membership():
    r = infer_all(
        subsets={("humain", "mortel"), ("mortel", "être")},
        instances={("platon", "humain")},
    )
    assert ("humain", "être") in r["subsets"]
    assert ("platon", "mortel") in r["instances"]
    assert ("platon", "être") in r["instances"]


def test_union_intersection_difference():
    r = infer_all(
        subsets=set(),
        instances={("a1", "a"), ("a2", "a"), ("b1", "b"), ("a2", "b")},
        set_ops={
            ("c", "union", "a", "b"),
            ("d", "intersection", "a", "b"),
            ("e", "difference", "a", "b"),
        },
    )
    assert ("a1", "c") in r["instances"] and ("b1", "c") in r["instances"]
    assert ("a2", "d") in r["instances"]
    assert ("a1", "d") not in r["instances"]
    assert ("a1", "e") in r["instances"]
    assert ("a2", "e") not in r["instances"]


def test_product_and_relation():
    r = infer_all(
        subsets=set(),
        instances={("a1", "a"), ("b1", "b")},
        set_ops={("p", "product", "a", "b")},
        decls={("r", "a", "b")},
        pairs={("r", "a1", "b1")},
    )
    assert (pair_symbol("a1", "b1"), "p") in r["instances"]
    assert ("r", "a1", "b1") in r["pairs"]
    assert ("a×b", "a1", "b1") in r["pairs"]
    assert ("a1", "a") in r["instances"]
