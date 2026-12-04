"""Cycles ⊆ et contradictions ∈/∉ : signalées, pas effacées en silence."""

from __future__ import annotations

from core.infer import infer_all


def _kinds(result: dict) -> list[str]:
    return [i["kind"] for i in result["inconsistencies"]]


def test_chain_has_no_cycle():
    r = infer_all(
        subsets={("humain", "mortel"), ("mortel", "etre")},
        instances={("platon", "humain")},
    )
    assert r["inconsistencies"] == []
    assert ("platon", "etre") in r["instances"]


def test_subset_cycle_is_an_equivalence_and_closure_kept():
    r = infer_all(subsets={("a", "b"), ("b", "a")}, instances={("x", "a")})
    assert r["inconsistencies"] == []
    assert r["equivalences"] == [{"sets": ["a", "b"]}]
    # la clôture reste calculée : A ≡ B, ce n'est pas une erreur
    assert ("a", "b") in r["subsets"] and ("b", "a") in r["subsets"]
    assert ("x", "b") in r["instances"]
    assert ("x", "a") in r["instances"]


def test_three_cycle_is_one_equivalence_class():
    r = infer_all(
        subsets={("a", "b"), ("b", "c"), ("c", "a")},
        instances=set(),
    )
    assert r["inconsistencies"] == []
    assert r["equivalences"] == [{"sets": ["a", "b", "c"]}]


def test_self_subset_is_a_trivial_equivalence():
    r = infer_all(subsets={("a", "a")}, instances=set())
    assert r["inconsistencies"] == []
    assert r["equivalences"] == [{"sets": ["a"]}]


def test_membership_contradiction_is_reported():
    r = infer_all(
        subsets=set(),
        instances={("x", "a")},
        negatives={("not_instance", "x", "a")},
    )
    # la négation l'emporte encore dans l'ensemble dérivé
    assert ("x", "a") not in r["instances"]
    assert ("x", "a") in r["neg_instances"]
    assert {
        "kind": "membership_contradiction",
        "element": "x",
        "set": "a",
    } in r["inconsistencies"]


def test_derived_membership_against_negation_is_a_contradiction():
    r = infer_all(
        subsets={("humain", "mortel")},
        instances={("socrate", "humain")},
        negatives={("not_instance", "socrate", "mortel")},
    )
    assert ("socrate", "humain") in r["instances"]
    assert ("socrate", "mortel") not in r["instances"]
    assert {
        "kind": "membership_contradiction",
        "element": "socrate",
        "set": "mortel",
    } in r["inconsistencies"]


def test_rule_exception_is_not_a_contradiction():
    r = infer_all(
        subsets=set(),
        instances={("pingui", "oiseau"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
        negatives={("not_instance", "pingui", "vole")},
    )
    assert r["inconsistencies"] == []
    assert ("toucan", "vole") in r["instances"]
    assert ("pingui", "vole") not in r["instances"]


def test_subset_contradiction_is_reported():
    r = infer_all(
        subsets={("oiseau", "animal"), ("canard", "oiseau")},
        instances=set(),
        negatives={("not_subset", "canard", "oiseau")},
    )
    assert ("canard", "oiseau") not in r["subsets"]
    assert {
        "kind": "subset_contradiction",
        "child": "canard",
        "parent": "oiseau",
    } in r["inconsistencies"]
    # la clôture transitive a été calculée avant le retrait de l'arête directe
    assert ("canard", "animal") in r["subsets"]


def test_var_rules_on_python_backend_are_signaled():
    r = infer_all(
        subsets=set(),
        instances=set(),
        var_rules=['link("parent",X,Z) :- link("parent",X,Y), link("parent",Y,Z).'],
    )
    assert _kinds(r) == ["asp_required"]
