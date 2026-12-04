"""Monde commun : projections, extension, actions sans écriture."""

from __future__ import annotations

from world.monde import (
    PHYSICAL_PREDICATES,
    Action,
    Atom,
    assemble,
    imagine,
    register_domain,
    unregister_domain,
)


def test_symbolic_and_digital_share_one_world():
    monde = assemble(
        graph={
            "subsets": {("humain", "mortel")},
            "instances": {("platon", "humain")},
        },
        digital={
            "slots": {
                "machine.cpu_pct": {"id": "machine.cpu_pct", "value": 91, "confidence": 1},
                "mail.utile_pending": {"id": "mail.utile_pending", "value": None, "confidence": 0},
            }
        },
    )
    assert monde.holds(Atom("symbolic", "in", ("platon", "mortel")))
    assert monde.holds(Atom("symbolic", "subset", ("humain", "mortel")))
    assert monde.holds(Atom("digital", "slot", ("machine.cpu_pct",), "91"))
    # slot non observé : absent de la projection
    assert not monde.holds(Atom("digital", "slot", ("mail.utile_pending",)))
    assert monde.domain("physical") == ()
    assert "entity" in PHYSICAL_PREDICATES


def test_cycle_is_equivalence_in_the_world():
    monde = assemble(
        graph={"subsets": {("a", "b"), ("b", "a")}, "instances": {("x", "a")}}
    )
    assert list(monde.equivalences) == [{"sets": ["a", "b"]}]
    assert monde.inconsistencies == ()
    assert monde.holds(Atom("symbolic", "equiv", ("a", "b")))
    assert monde.holds(Atom("symbolic", "in", ("x", "b")))


def test_physical_observation_and_extra_domain():
    monde = assemble(
        physical=[{"pred": "entity", "args": ["bras"], "value": None},
                  {"pred": "pose", "args": ["bras"], "value": "x=0"}],
    )
    assert monde.holds(Atom("physical", "entity", ("bras",)))
    assert monde.holds(Atom("physical", "pose", ("bras",), "x=0"))

    def project_lab(source):
        return [Atom("lab", "bench", (str(source),))]

    register_domain("lab", project_lab)
    try:
        extended = assemble(extra={"lab": "paillasse"})
        assert extended.holds(Atom("lab", "bench", ("paillasse",)))
    finally:
        unregister_domain("lab")


def test_action_derives_membership_without_writing():
    monde = assemble(graph={"instances": {("platon", "humain")}})
    action = Action(
        "classer_mortel",
        preconditions=(Atom("symbolic", "in", ("platon", "humain")),),
        add=(Atom("symbolic", "subset", ("humain", "mortel")),),
    )
    out = imagine(monde, action)
    assert out["ok"] is True
    assert out["written"] is False
    assert out["hitl"] == "pending"
    assert out["monde"].holds(Atom("symbolic", "in", ("platon", "mortel")))
    # le monde de départ n'a pas bougé
    assert not monde.holds(Atom("symbolic", "subset", ("humain", "mortel")))


def test_action_refuses_contradiction_and_missing_precondition():
    monde = assemble(graph={"instances": {("platon", "humain")}})
    bad = Action(
        "nier",
        add=(Atom("symbolic", "not_in", ("platon", "humain")),),
    )
    refused = imagine(monde, bad)
    assert refused["ok"] is False and refused["refused"] is True
    assert refused["written"] is False
    assert "monde" not in refused

    missing = Action(
        "autre",
        preconditions=(Atom("symbolic", "in", ("nul", "rien")),),
    )
    blocked = imagine(monde, missing)
    assert blocked["hitl"] == "not_applicable"
    assert blocked["missing"][0]["args"] == ["nul", "rien"]


def test_action_can_set_a_digital_slot_and_a_pose():
    monde = assemble(digital={"slots": {}})
    action = Action(
        "surchauffe",
        add=(
            Atom("digital", "slot", ("machine.cpu_pct",), "95"),
            Atom("physical", "sensor", ("cpu",), "hot"),
        ),
    )
    out = imagine(monde, action)
    assert out["ok"] is True
    successor = out["monde"]
    assert successor.holds(Atom("digital", "slot", ("machine.cpu_pct",), "95"))
    assert successor.holds(Atom("physical", "sensor", ("cpu",), "hot"))
    assert monde.domain("digital") == ()
