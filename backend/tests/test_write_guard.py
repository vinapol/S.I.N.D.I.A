"""Écritures : contradiction refusée, exception et cycle acceptés."""

from __future__ import annotations

from core.write_guard import assess_write


def _g(**kwargs) -> dict:
    base = {
        "subsets": set(),
        "instances": set(),
        "set_ops": set(),
        "decls": set(),
        "pairs": set(),
        "rules": set(),
        "negatives": set(),
    }
    base.update(kwargs)
    return base


def test_direct_membership_contradiction_is_refused():
    g = _g(instances={("x", "a")})
    refused = assess_write(g, ("negative", "not_instance", "x", "a"))
    assert refused is not None and refused["refused"] is True
    assert refused["ok"] is False
    assert "x ∈ a" in refused["error"] and "x ∉ a" in refused["error"]
    assert refused["contradictions"][0]["kind"] == "membership_contradiction"


def test_inclusion_contradiction_is_refused_both_ways():
    g = _g(
        subsets={("humain", "mortel")},
        instances={("socrate", "humain")},
    )
    refused = assess_write(g, ("negative", "not_instance", "socrate", "mortel"))
    assert refused and refused["refused"]
    assert refused["contradictions"][0]["set"] == "mortel"

    g2 = _g(
        subsets={("humain", "mortel")},
        negatives={("not_instance", "socrate", "mortel")},
    )
    refused = assess_write(g2, ("instance", "socrate", "humain"))
    assert refused and "socrate ∈ mortel" in refused["error"]


def test_subset_atom_contradiction_is_refused():
    g = _g(subsets={("canard", "oiseau")})
    refused = assess_write(g, ("negative", "not_subset", "canard", "oiseau"))
    assert refused and refused["contradictions"][0]["kind"] == "subset_contradiction"


def test_rule_exception_is_accepted():
    g = _g(
        instances={("pingui", "oiseau"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
    )
    assert assess_write(g, ("negative", "not_instance", "pingui", "vole")) is None

    g2 = _g(
        rules={("oiseau", "vole", "")},
        negatives={("not_instance", "pingui", "vole")},
    )
    assert assess_write(g2, ("instance", "pingui", "oiseau")) is None


def test_named_exception_on_rule_is_accepted():
    g = _g(instances={("pingui", "oiseau"), ("pingui", "pingouin")})
    assert assess_write(g, ("rule", "oiseau", "vole", "pingouin")) is None


def test_subset_cycle_is_accepted():
    g = _g(subsets={("a", "b")}, instances={("x", "a")})
    assert assess_write(g, ("subset", "b", "a")) is None


def test_unrelated_fact_on_a_clean_graph_is_accepted():
    g = _g(instances={("x", "a")})
    assert assess_write(g, ("instance", "y", "b")) is None
