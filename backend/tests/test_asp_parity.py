"""Parité clingo / infer_all, plus règles à variables et contraintes."""

from __future__ import annotations

import pytest

from core.asp_backend import AspError, infer_clingo
from core.infer import infer_all
from core.infer_symbols import pair_symbol


def _same(py: dict, asp: dict) -> None:
    for key in ("subsets", "instances", "pairs", "neg_instances", "neg_subsets"):
        assert py[key] == asp[key], (key, py[key], asp[key])
    assert py["inconsistencies"] == asp["inconsistencies"]
    assert py["equivalences"] == asp["equivalences"]


def _parity(**kwargs):
    py = infer_all(**kwargs, backend="python")
    asp = infer_all(**kwargs, backend="clingo")
    _same(py, asp)


def test_subset_and_membership():
    _parity(
        subsets={("humain", "mortel"), ("mortel", "etre")},
        instances={("platon", "humain")},
    )


def test_union_intersection_difference():
    _parity(
        subsets=set(),
        instances={("a1", "a"), ("a2", "a"), ("b1", "b"), ("a2", "b")},
        set_ops={
            ("c", "union", "a", "b"),
            ("d", "intersection", "a", "b"),
            ("e", "difference", "a", "b"),
        },
    )


def test_product_and_relation():
    _parity(
        subsets=set(),
        instances={("a1", "a"), ("b1", "b")},
        set_ops={("p", "product", "a", "b")},
        decls={("r", "a", "b")},
        pairs={("r", "a1", "b1")},
    )
    r = infer_all(
        subsets=set(),
        instances={("a1", "a"), ("b1", "b")},
        set_ops={("p", "product", "a", "b")},
        decls={("r", "a", "b")},
        pairs={("r", "a1", "b1")},
        backend="clingo",
    )
    assert (pair_symbol("a1", "b1"), "p") in r["instances"]
    assert ("a×b", "a1", "b1") in r["pairs"]


def test_rules_chain_exception_and_subset_feed():
    _parity(
        subsets=set(),
        instances={("x", "a")},
        rules={("a", "b", ""), ("b", "c", "")},
    )
    _parity(
        subsets=set(),
        instances={("pingui", "oiseau"), ("pingui", "pingouin"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "pingouin")},
    )
    _parity(
        subsets={("vole", "animal")},
        instances={("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
    )


def test_negation_blocks_without_being_a_contradiction():
    _parity(
        subsets=set(),
        instances={("pingui", "oiseau"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
        negatives={("not_instance", "pingui", "vole")},
    )


def test_contradictions_and_cycle_match():
    _parity(
        subsets={("a", "b"), ("b", "a")},
        instances={("x", "a")},
        negatives={("not_instance", "x", "b")},
    )
    _parity(
        subsets={("canard", "oiseau"), ("oiseau", "animal")},
        instances=set(),
        negatives={("not_subset", "canard", "oiseau")},
    )


def test_decl_order_matches_sorted_clingo():
    """Deux déclarations qui pourraient s'alimenter : l'ordre trié est fixé.

    ``a×b`` est traité avant ``r``, donc la déclaration nommée ``a×b`` ne
    voit pas encore les paires produites par ``r``.
    """
    kwargs = dict(
        subsets=set(),
        instances={("a1", "a"), ("b1", "b")},
        decls={("r", "a", "b"), ("a×b", "u", "v")},
        pairs={("r", "a1", "b1")},
    )
    _parity(**kwargs)
    r = infer_all(**kwargs)
    assert ("a×b", "a1", "b1") in r["pairs"]
    assert ("u×v", "a1", "b1") not in r["pairs"]


def test_empty_graph():
    _parity(subsets=set(), instances=set())


def test_difference_does_not_retract_once_added():
    """∖ regarde l'instantané du pas : un élément entré reste, même s'il
    rejoint ensuite l'ensemble soustrait. Les deux backends doivent suivre."""
    _parity(
        subsets=set(),
        instances={("x", "a")},
        set_ops={("c", "difference", "a", "b"), ("b", "union", "c", "z")},
    )


def test_backend_switch_env(monkeypatch):
    monkeypatch.setenv("INFER_BACKEND", "clingo")
    r = infer_all(subsets={("a", "b")}, instances={("x", "a")})
    assert ("x", "b") in r["instances"]
    monkeypatch.setenv("INFER_BACKEND", "python")
    r2 = infer_all(subsets={("a", "b")}, instances={("x", "a")})
    assert r["instances"] == r2["instances"]
    assert r["inconsistencies"] == r2["inconsistencies"]


def test_variable_rule_transitivity():
    r = infer_clingo(
        subsets=set(),
        instances=set(),
        pairs={("parent", "a", "b"), ("parent", "b", "c"), ("parent", "c", "d")},
        var_rules=[
            'link("parent",X,Z) :- link("parent",X,Y), link("parent",Y,Z).'
        ],
    )
    assert ("parent", "a", "c") in r["pairs"]
    assert ("parent", "a", "d") in r["pairs"]
    assert ("parent", "b", "d") in r["pairs"]
    assert ("parent", "a", "b") in r["pairs"]
    # le moteur Python ignore ces règles et le signale
    py = infer_all(
        subsets=set(),
        instances=set(),
        pairs={("parent", "a", "b"), ("parent", "b", "c")},
        var_rules=[
            'link("parent",X,Z) :- link("parent",X,Y), link("parent",Y,Z).'
        ],
    )
    assert ("parent", "a", "c") not in py["pairs"]
    assert any(i["kind"] == "asp_required" for i in py["inconsistencies"])


def test_integrity_constraint_is_reported_not_fatal():
    r = infer_all(
        subsets=set(),
        instances={("x", "poisson"), ("x", "mammifere")},
        constraints=[':- in(X,"poisson"), in(X,"mammifere").'],
        backend="clingo",
    )
    assert ("x", "poisson") in r["instances"]
    assert ("x", "mammifere") in r["instances"]
    kinds = [i for i in r["inconsistencies"] if i["kind"] == "integrity"]
    assert len(kinds) == 1
    assert "poisson" in kinds[0]["constraint"]


def test_script_injection_refused():
    with pytest.raises(AspError):
        infer_clingo(
            subsets=set(),
            instances=set(),
            var_rules=["#script (python)\nprint(1)\n#end."],
        )
