"""Causalité graphe — règles d'ensemble, applications, équivalences."""

from __future__ import annotations

from core.infer import infer_all
from core.infer_apps import is_functional, list_applications
from core.infer_equiv import close_equivalence, propagate_instances_via_equiv


def test_equivalence_closure_and_propagation():
    pairs = {("egal", "a", "b"), ("egal", "b", "c")}
    closed = close_equivalence(pairs, "egal", universe={"a", "b", "c"})
    assert ("egal", "a", "c") in closed  # transitif
    assert ("egal", "b", "a") in closed  # symétrique
    assert ("egal", "a", "a") in closed  # réflexif

    inst = {("a", "humain")}
    out = propagate_instances_via_equiv(inst, closed)
    assert ("b", "humain") in out
    assert ("c", "humain") in out


def test_application_functional_and_compose():
    pairs = {
        ("f", "x", "y"),
        ("g", "y", "z"),
        ("f", "u", "v"),
    }
    assert is_functional(pairs, "f")
    apps = list_applications(pairs, marked={"f", "g"})
    rels = {a["rel"] for a in apps}
    assert "f" in rels and "g" in rels

    from core.infer_apps import compose_applications

    composed = compose_applications(pairs, apps)
    assert any(r.startswith("comp_g_f") and a == "x" and b == "z" for r, a, b in composed)


def test_infer_all_includes_apps_and_equiv():
    r = infer_all(
        subsets=set(),
        instances={
            ("egal", "equivalence"),
            ("f", "application"),
            ("alice", "humain"),
        },
        decls={("f", "humain", "ville")},
        pairs={
            ("egal", "alice", "ali"),
            ("f", "alice", "paris"),
        },
        rules={("humain", "mortel", "")},
    )
    assert ("ali", "humain") in r["instances"]  # via ≡
    assert ("alice", "mortel") in r["instances"]  # via règle
    assert ("ali", "mortel") in r["instances"]  # ≡ puis règle / prop
    assert "egal" in r["equiv_relations"]
    assert any(a["rel"] == "f" for a in r["applications"])


def test_set_rule_still_works():
    r = infer_all(
        subsets={("oiseau", "animal")},
        instances={("toucan", "oiseau")},
        rules={("animal", "vivant", "")},
    )
    assert ("toucan", "animal") in r["instances"]
    assert ("toucan", "vivant") in r["instances"]
