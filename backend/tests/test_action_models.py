"""Catalogue de modèles d'action : préconditions à seuil, pas d'effet machine."""

from __future__ import annotations

import pytest

from world.action_models import (
    CATALOG,
    ActionModel,
    build_action,
    refuse_observation_effects,
)
from world.monde import Action, Atom, assemble
from world.plan_actions import action_for_goal
from world.prediction import EXECUTOR_PRIORS, HORIZON_S, DEFAULT_HORIZON_S, predict

UID = "test-models-user"

_EXPECTED = {
    "ajouter_fait",
    "corriger_fait",
    "verifier_fait",
    "classer_mails",
    "archiver_mails",
    "etiqueter_mails",
    "creer_note",
    "deplacer_fichier",
    "resumer_document",
    "creer_rappel",
    "supprimer_rappel",
    "explorer_code",
    "lancer_tests",
}


def test_catalog_covers_exactly_thirteen_executors():
    from world.executors import known_executors

    assert set(CATALOG) == _EXPECTED
    assert len(CATALOG) == 13
    known = set(known_executors())
    assert _EXPECTED <= known
    for name in _EXPECTED:
        assert CATALOG[name].executor == name


def test_no_default_preconditions_keeps_legacy_shape():
    legacy = Action("lancer_tests", add=(Atom("digital", "report", ("t.py",), ""),))
    built = build_action("lancer_tests", add=(Atom("digital", "report", ("t.py",), ""),))
    assert built.name == legacy.name
    assert built.add == legacy.add
    assert built.delete == legacy.delete
    assert built.preconditions == ()
    assert all(t.default is None for m in CATALOG.values() for t in m.tunables)


def test_active_tunable_adds_precondition(monkeypatch):
    import world.threshold_learning as thr

    thr.set_backend("memory")
    thr.clear_memory()
    thr.activate_param(
        UID,
        "lancer_tests",
        "ram_max",
        slot="machine.ram_pct",
        cmp="lt",
        value=62,
        now=1_800_000_000.0,
    )
    action = build_action(
        "lancer_tests",
        add=(Atom("digital", "report", ("t.py",), ""),),
        user_id=UID,
    )
    assert len(action.preconditions) == 1
    pre = action.preconditions[0]
    assert pre.domain == "digital" and pre.pred == "slot"
    assert pre.args == ("machine.ram_pct",)
    assert pre.cmp == "lt"
    assert pre.value in {"62", "62.0"}


def test_observation_slots_cannot_be_effects():
    bad = (Atom("digital", "slot", ("machine.cpu_pct",), "10"),)
    with pytest.raises(ValueError, match="observation"):
        build_action("creer_note", add=bad)
    with pytest.raises(ValueError, match="observation"):
        ActionModel("x", "x", 60, 0.5).check_effects(add=bad)
    with pytest.raises(ValueError, match="observation"):
        refuse_observation_effects(delete=(Atom("digital", "slot", ("network.up",), "0"),))
    with pytest.raises(ValueError, match="observation"):
        build_action("creer_note", delete=(Atom("digital", "slot", ("battery.pct",), "1"),))
    with pytest.raises(ValueError, match="observation"):
        build_action("creer_note", add=(Atom("digital", "slot", ("time.hour",), "12"),))


def test_action_for_goal_unchanged_without_thresholds():
    note = action_for_goal("créer une note courses : lait", "organisation")
    assert note is not None
    assert note.name == "creer_note"
    assert note.preconditions == ()
    assert note.add[0].pred == "file"
    assert action_for_goal("baisser le cpu", "organisation") is None
    mail = action_for_goal("archiver les mails", "mail")
    assert mail is not None and mail.name == "archiver_mails" and mail.preconditions == ()


def test_prediction_priors_and_horizons_unchanged():
    assert EXECUTOR_PRIORS["creer_note"] == 0.95
    assert EXECUTOR_PRIORS["lancer_tests"] == 0.7
    assert EXECUTOR_PRIORS["explorer_code"] == 0.8
    assert HORIZON_S["lancer_tests"] == 300
    assert HORIZON_S["explorer_code"] == 600
    assert HORIZON_S["verifier_fait"] == 60
    assert HORIZON_S["resumer_document"] == 120
    assert HORIZON_S.get("creer_note", DEFAULT_HORIZON_S) == 60
    action = build_action("ajouter_fait", add=(Atom("symbolic", "in", ("a", "b")),))
    pred = predict(assemble(), action, now=1_800_000_000.0)
    assert pred is not None
    assert pred["prior"] == 0.9
    assert pred["horizon_s"] == 60
