"""Phase G — confiance Atom + séquences (joint = min)."""

from __future__ import annotations

import pytest

from world.monde import Atom, assemble
from world.monde_hitl import atom_from_dict, atom_to_dict
from world.prediction import atom_dict, predict
from world.sequences import (
    AtomSequence,
    combine_confidences,
    make_sequence,
    sequence_from_dicts,
)
from world.monde import Action


def test_atom_confidence_default_none_and_equality():
    a = Atom("digital", "file", ("a.txt",), "x")
    assert a.confidence is None
    b = Atom("digital", "file", ("a.txt",), "x", confidence=0.7)
    # compare=False : même fait pour holds / set
    assert a == b
    assert a.key() == b.key()
    assert hash(a) == hash(b)
    assert b.confidence == pytest.approx(0.7)


def test_atom_confidence_roundtrip_dict():
    atom = Atom("symbolic", "in", ("platon", "humain"), confidence=0.85)
    raw = atom_to_dict(atom)
    assert raw["confidence"] == pytest.approx(0.85)
    # P6b : la confiance du dict (client / sérialisation) est ignorée
    back = atom_from_dict(raw)
    assert back.confidence is None
    # Recalcul serveur explicite (prior du modèle d'action)
    from world.prediction import prior_for

    server = atom_from_dict(raw, action="creer_note")
    assert server.confidence == pytest.approx(prior_for("creer_note"))
    assert server.domain == "symbolic" and server.pred == "in"
    # Override serveur explicite
    forced = atom_from_dict(raw, confidence=0.85)
    assert forced.confidence == pytest.approx(0.85)
    plain = atom_from_dict({"domain": "digital", "pred": "slot", "args": ["x"]})
    assert plain.confidence is None
    assert "confidence" not in atom_to_dict(plain)


def test_project_digital_and_physical_pass_confidence():
    monde = assemble(
        digital={
            "slots": {
                "machine.cpu_pct": {
                    "id": "machine.cpu_pct",
                    "value": 42,
                    "confidence": 0.91,
                }
            }
        },
        physical=[
            {
                "pred": "sensor",
                "args": ["cpu"],
                "value": "ok",
                "confidence": 0.6,
            }
        ],
    )
    cpu = [a for a in monde.atoms if a.pred == "slot" and a.args == ("machine.cpu_pct",)]
    sens = [a for a in monde.atoms if a.pred == "sensor"]
    assert cpu and cpu[0].confidence == pytest.approx(0.91)
    assert sens and sens[0].confidence == pytest.approx(0.6)


def test_combine_confidences_min_is_default():
    assert combine_confidences([0.9, 0.4, 0.7]) == pytest.approx(0.4)
    assert combine_confidences([0.9, 0.4, 0.7], mode="product") == pytest.approx(0.252)
    assert combine_confidences([None, None]) is None
    assert combine_confidences([None, 0.5, 0.8]) == pytest.approx(0.5)


def test_atom_sequence_joint_confidence():
    seq = make_sequence(
        [
            Atom("digital", "file", ("a.txt",), "1", confidence=0.9),
            Atom("digital", "file", ("b.txt",), "2", confidence=0.55),
            Atom("symbolic", "in", ("x", "y"), confidence=0.8),
        ]
    )
    assert isinstance(seq, AtomSequence)
    assert seq.joint_confidence == pytest.approx(0.55)
    assert seq.combine == "min"
    assert len(seq.atoms) == 3
    dumped = seq.to_dict()
    assert dumped["joint_confidence"] == pytest.approx(0.55)
    assert dumped["length"] == 3

    # Sans contexte serveur : confiances client ignorées → joint None
    restored = sequence_from_dicts(dumped["atoms"])
    assert restored.joint_confidence is None
    # Confiances serveur fournies explicitement
    restored_srv = sequence_from_dicts(
        [
            {**atom_to_dict(a), "confidence": 1.0}
            for a in seq.atoms
        ],
        action="creer_note",
    )
    from world.prediction import prior_for

    assert restored_srv.joint_confidence == pytest.approx(prior_for("creer_note"))


def test_predict_attaches_sequence_metadata():
    monde = assemble()
    action = Action(
        "creer_note",
        add=(
            Atom("digital", "file", ("a.txt",), "x"),
            Atom("digital", "file", ("b.txt",), "y"),
        ),
    )
    pred = predict(monde, action)
    assert pred is not None
    assert pred.get("sequence")
    assert pred["sequence"]["length"] == 2
    assert pred["sequence"]["combine"] == "min"
    assert pred["sequence"]["joint_confidence"] == pytest.approx(
        min(row["conf"] for row in pred["expected_add"])
    )
    # atom_dict roundtrip conserve confidence si présente
    tagged = Atom("digital", "slot", ("s",), "1", confidence=0.33)
    d = atom_dict(tagged)
    assert d["confidence"] == pytest.approx(0.33)
