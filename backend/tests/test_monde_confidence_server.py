"""P6b — confidence recalculée côté serveur ; valeur client ignorée."""

from __future__ import annotations

import pytest

import world.action_stats as st
from world.monde import Atom
from world.monde_hitl import atom_from_dict, server_atom_confidence
from world.prediction import EXECUTOR_PRIORS, STATS_MIN_N, prior_for
from world.sequences import combine_confidences, sequence_from_dicts


T0 = 1_800_000_000.0
UID = "test-conf-server"


@pytest.fixture(autouse=True)
def _memory():
    st.set_stats_backend("memory")
    st.clear_memory()
    yield
    st.clear_memory()


def test_atom_from_dict_ignores_client_confidence():
    raw = {
        "domain": "digital",
        "pred": "file",
        "args": ["a.txt"],
        "value": "x",
        "confidence": 1.0,
    }
    atom = atom_from_dict(raw)
    assert atom.confidence is None
    # Seuil / prior : pas de confiance client à 1.0
    assert server_atom_confidence(raw) is None


def test_server_confidence_uses_prior_not_client():
    raw = {
        "domain": "digital",
        "pred": "file",
        "args": ["note.md"],
        "value": "hi",
        "confidence": 1.0,
    }
    conf = server_atom_confidence(raw, action="creer_note")
    assert conf == pytest.approx(prior_for("creer_note"))
    assert conf < 1.0
    atom = atom_from_dict(raw, action="creer_note")
    assert atom.confidence == pytest.approx(conf)


def test_server_confidence_uses_action_stats_when_enough_n():
    for i in range(int(STATS_MIN_N)):
        st.record_outcome(
            UID,
            "creer_note",
            {
                "real": True,
                "status": "success",
                "checks": [
                    {
                        "ok": True,
                        "effect": "add",
                        "atom": {
                            "domain": "digital",
                            "pred": "file",
                            "args": ["a.txt"],
                            "value": "x",
                        },
                    }
                ],
                "comparison": {"class": "confirmed", "surprise_bits": 0.1},
            },
            now=T0 + i,
        )
    stats = st.action_stats(UID, "creer_note", now=T0 + 10)
    raw = {
        "domain": "digital",
        "pred": "file",
        "args": ["a.txt"],
        "value": "x",
        "confidence": 0.01,
    }
    conf = server_atom_confidence(
        raw, action="creer_note", stats=stats, effect="add"
    )
    assert conf == pytest.approx(stats["effects"]["add:digital:file"]["model_mean"])
    assert conf != pytest.approx(0.01)
    assert conf != pytest.approx(1.0)


def test_client_confidence_does_not_pass_prediction_min_threshold():
    """Un client à 1.0 ne doit pas forcer le passage d'un seuil bas."""
    from causality.engine import PREDICTION_MIN_CONFIANCE

    raw = {
        "domain": "digital",
        "pred": "file",
        "args": ["x"],
        "confidence": 1.0,
    }
    # Sans contexte serveur → None < seuil
    assert atom_from_dict(raw).confidence is None
    # Prior catalogue (ex. ~0.7) — pas 1.0 client
    server = atom_from_dict(raw, action="creer_note").confidence
    assert server is not None
    assert server == pytest.approx(EXECUTOR_PRIORS.get("creer_note", 0.6))
    # Même si le seuil est haut, la valeur client 1.0 n'est pas utilisée
    fake_seuil = 0.99
    assert server < fake_seuil
    assert 1.0 >= fake_seuil
    assert PREDICTION_MIN_CONFIANCE <= 1.0


def test_sequence_from_dicts_ignores_client_and_recomputes():
    rows = [
        {
            "domain": "digital",
            "pred": "file",
            "args": ["a"],
            "value": "1",
            "confidence": 1.0,
        },
        {
            "domain": "digital",
            "pred": "file",
            "args": ["b"],
            "value": "2",
            "confidence": 1.0,
        },
    ]
    plain = sequence_from_dicts(rows)
    assert all(a.confidence is None for a in plain.atoms)
    assert plain.joint_confidence is None

    seq = sequence_from_dicts(rows, action="creer_note")
    prior = prior_for("creer_note")
    assert all(a.confidence == pytest.approx(prior) for a in seq.atoms)
    assert seq.joint_confidence == pytest.approx(prior)
    assert combine_confidences([1.0, 1.0]) == pytest.approx(1.0)
    assert seq.joint_confidence != pytest.approx(1.0)
