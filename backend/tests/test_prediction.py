"""Prédiction avant action : diff d'imagine, confiance a priori, horizon."""

from __future__ import annotations

import pytest

from world.monde import Action, Atom, assemble
from world.prediction import EXECUTOR_PRIORS, MODEL_ONLY_PRIOR, describe, predict


def _world():
    return assemble(
        graph={"subsets": {("humain", "mortel")}},
        digital={"slots": {"code.exploration_active": {"value": "0", "confidence": 1.0}}},
    )


def test_direct_and_derived_effects_with_prior_confidence():
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    pred = predict(_world(), action, now=1000.0)
    assert pred["basis"] == "prior"
    assert pred["prior"] == EXECUTOR_PRIORS["ajouter_fait"]
    assert [a["args"] for a in pred["expected_add"]] == [["platon", "humain"]]
    assert pred["expected_add"][0]["kind"] == "direct"
    derived = {tuple(a["args"]) for a in pred["expected_derived"]}
    assert ("platon", "mortel") in derived
    assert all(a["conf"] < pred["prior"] for a in pred["expected_derived"])
    assert pred["horizon_s"] == 60 and pred["expires_at"] == 1060.0
    assert pred["before"][0]["present"] is False


def test_slot_change_is_not_reported_as_a_loss():
    action = Action(
        "explorer_code",
        add=(Atom("digital", "slot", ("code.exploration_active",), "1"),),
    )
    pred = predict(_world(), action, now=0.0)
    assert pred["expected_remove"] == []
    assert pred["expected_derived"] == []
    assert pred["before"][0]["value"] == "0"


def test_delete_and_lost_consequences_are_expected_removals():
    monde = assemble(graph={"subsets": {("humain", "mortel")}, "instances": {("platon", "humain")}})
    action = Action("corriger_fait", delete=(Atom("symbolic", "in", ("platon", "humain")),))
    pred = predict(monde, action, now=0.0)
    kinds = {(tuple(a["args"]), a["kind"]) for a in pred["expected_remove"]}
    assert (("platon", "humain"), "direct") in kinds
    assert (("platon", "mortel"), "derived") in kinds


def test_impossible_action_has_no_prediction():
    monde = assemble(graph={"negatives": {("not_instance", "platon", "humain")}})
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    assert predict(monde, action) is None


def test_unmet_threshold_has_no_prediction():
    monde = assemble(digital={"slots": {"machine.ram_pct": {"value": 95, "confidence": 1.0}}})
    action = Action(
        "lancer_tests",
        preconditions=(Atom("digital", "slot", ("machine.ram_pct",), "80", cmp="lt"),),
    )
    assert predict(monde, action) is None


def test_physical_effect_gets_expiry_from_horizon():
    action = Action("poser", add=(Atom("physical", "etat", ("iphone", "orientation"), "a_plat"),))
    pred = predict(assemble(), action, now=50.0, horizon_s=30)
    assert pred["expected_add"][0]["expires_at"] == 80.0


def test_machine_action_is_observation_only():
    pred = predict(assemble(), Action("reduire_cpu"), now=0.0)
    assert pred["prior"] == MODEL_ONLY_PRIOR
    assert pred["real"] is False
    assert pred["expected_add"] == []
    assert any("observés" in n for n in pred["notes"])


def test_model_only_execution_lowers_prior():
    action = Action("creer_note", add=(Atom("digital", "file", ("a.txt",), "x"),))
    pred = predict(assemble(), action, execution={"model_only": True, "real": False})
    assert pred["prior"] == MODEL_ONLY_PRIOR and pred["real"] is False


def test_describe_lists_expectations_in_french():
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    pred = predict(_world(), action, now=0.0)
    lines = describe(pred, lambda a: "/".join(a["args"]))
    assert lines[0].startswith("Réussite estimée : 90 %")
    assert "+ platon/humain (90 %)" in lines
    assert any("dérivée" in line for line in lines)


def test_expected_passive_only_with_passive_data():
    action = Action("poser", add=(Atom("physical", "etat", ("iphone", "orientation"), "a_plat"),))
    bare = predict(assemble(), action, now=50.0, horizon_s=30)
    assert bare["expected_passive"] == []
    assert "p_persist" not in bare["expected_add"][0]

    def passive(ref, horizon, current):
        return {
            "p_change": 0.2,
            "p_expired": 0.4,
            "expected_value": current,
            "sigma": 0.0,
            "n_eff": 12,
            "basis": "passif(n=12)",
            "kind": "transition",
        }

    with_p = predict(assemble(), action, now=50.0, horizon_s=30, passive=passive)
    assert with_p["expected_passive"]
    assert with_p["expected_passive"][0]["basis"].startswith("passif(")
    conf0 = bare["expected_add"][0]["conf"]
    conf1 = with_p["expected_add"][0]["conf"]
    assert conf1 == pytest.approx(conf0 * 0.6, abs=1e-3)
    assert with_p["expected_add"][0]["p_persist"] == pytest.approx(0.6)


def test_physical_conf_unchanged_without_passive_basis():
    action = Action("poser", add=(Atom("physical", "etat", ("iphone", "orientation"), "a_plat"),))

    def unknown(ref, horizon, current):
        return {
            "p_change": 0.9,
            "p_expired": 0.9,
            "expected_value": current,
            "sigma": 1.0,
            "n_eff": 2,
            "basis": "inconnu",
        }

    pred = predict(assemble(), action, now=0.0, horizon_s=30, passive=unknown)
    assert pred["expected_add"][0]["conf"] == pred["prior"]
    assert pred["expected_passive"] == []
