"""COMMON_SET — parse déterministe + intersection des ∈ dérivés."""

from __future__ import annotations

from input.parse_guard import catch_common_set, correct_intent, fast_path
from tools.inference_tools import common_sets


def test_catch_common_set_phrases():
    cases = [
        "quel est le premier ensemble commun entre mozart et einstein ?",
        "Quelle relation y a-t-il entre mozart et épicure dans ton graph de relations ?",
        "ensemble commun de socrate et platon",
        "quelle relation entre mozart et einstein ?",
    ]
    for msg in cases:
        caught = catch_common_set(msg)
        assert caught is not None, msg
        intent, payload = caught
        assert intent == "COMMON_SET"
        assert payload["left_el"]
        assert payload["right_el"]
        assert payload["left_el"] != payload["right_el"]


def test_fast_path_common_set():
    fp = fast_path("premier ensemble commun entre mozart et einstein ?")
    assert fp is not None
    assert fp[0] == "COMMON_SET"
    assert fp[1]["left_el"] == "mozart"
    assert fp[1]["right_el"] == "einstein"


def test_correct_intent_overrides_fill_and_deduce():
    msg = "quelle relation y a-t-il entre mozart et einstein dans ton graph ?"
    for bad in ("FILL_RELATIONS", "DEDUCE", "CHITCHAT"):
        intent, payload = correct_intent(msg, bad, {"content": msg})
        assert intent == "COMMON_SET"
        assert payload["left_el"] == "mozart"
        assert payload["right_el"] == "einstein"


def test_common_sets_lca(monkeypatch):
    """mozart∈compositeur⊆humain, einstein∈physicien⊆humain → specific=humain."""

    def fake_graph(_uid: str):
        return {
            "subsets": {("compositeur", "humain"), ("physicien", "humain")},
            "instances": {
                ("mozart", "compositeur"),
                ("einstein", "physicien"),
            },
            "set_ops": set(),
            "decls": set(),
            "pairs": set(),
            "rules": set(),
            "negatives": set(),
        }

    monkeypatch.setattr(
        "tools.inference_tools.get_graph", fake_graph
    )
    out = common_sets("test", "mozart", "einstein")
    assert out["ok"] is True
    assert "humain" in out["common"]
    assert "humain" in out["specific"]
    assert "compositeur" not in out["common"]
    assert "physicien" not in out["common"]
