"""Phase 12 — simulateur « et si… » (parse + dry-run sans WRITE)."""

from __future__ import annotations

import world.simulate as sim_mod
from input.parse_guard import fast_path
from world.simulate import (
    format_simulation_reply,
    is_simulate_utterance,
    parse_hypothesis,
    simulate,
)


def test_parse_cpu_depasse_90():
    h = parse_hypothesis("et si le cpu dépasse 90 %")
    assert h.get("metrique") == "cpu_pct"
    assert h.get("valeur") == 90.0


def test_parse_ram_sous():
    h = parse_hypothesis("simule la ram sous 50")
    assert h["metrique"] == "ram_pct"
    assert h["valeur"] == 50.0
    assert h["op"] == "<"


def test_parse_nuit_sans_chiffre():
    h = parse_hypothesis("et si c'est la nuit")
    assert h["metrique"] == "nuit"
    assert h["valeur"] == 1.0


def test_is_simulate_utterance():
    assert is_simulate_utterance("et si le cpu dépasse 90")
    assert is_simulate_utterance("simuler ram à 95")
    assert not is_simulate_utterance("quelle est la charge cpu ?")


def test_fast_path_simulate():
    i, p = fast_path("et si le cpu dépasse 90")
    assert i == "SIMULATE"
    assert "cpu" in (p.get("text") or "").lower()


def test_simulate_dry_run_no_write(monkeypatch):
    """Aucune connexion WRITE : on stubbe lectures + declenchee."""
    regles = [
        {
            "id": "r1",
            "declencheur": "anomalie",
            "metrique": "cpu_pct",
            "op": ">",
            "seuil": 80.0,
            "periodes": 1,
            "action_kind": "predire",
            "prediction": "surcharge cpu",
            "delai_s": 60,
            "confiance": 0.7,
            "active": True,
            "anti_spam_s": 0,
        }
    ]
    monkeypatch.setattr(
        sim_mod,
        "_latest_measures",
        lambda uid: {
            "cpu_pct": {
                "metrique": "cpu_pct",
                "valeur": 20.0,
                "unite": "%",
                "anomalie": False,
            }
        },
    )
    monkeypatch.setattr(sim_mod, "_load_regles", lambda uid: regles)
    monkeypatch.setattr(sim_mod, "_graph_hints", lambda uid, m: [])

    res = simulate("moise", text="et si le cpu dépasse 95")
    assert res["ok"] is True
    assert res["persisted"] is False
    assert res["hypothesis"]["valeur"] == 95.0
    kinds = {e["kind"] for e in res["timeline"]}
    assert "hypothese" in kinds
    assert "predire" in kinds
    reply = format_simulation_reply(res)
    assert "aucune écriture" in reply.lower() or "persisté" in reply.lower()


def test_simulate_ignore_low_confidence_predire(monkeypatch):
    regles = [
        {
            "id": "r-low",
            "declencheur": "anomalie",
            "metrique": "cpu_pct",
            "op": ">",
            "seuil": 50.0,
            "periodes": 1,
            "action_kind": "predire",
            "prediction": "bruit",
            "delai_s": 0,
            "confiance": 0.1,
            "active": True,
            "anti_spam_s": 0,
        }
    ]
    monkeypatch.setattr(sim_mod, "_latest_measures", lambda uid: {})
    monkeypatch.setattr(sim_mod, "_load_regles", lambda uid: regles)
    monkeypatch.setattr(sim_mod, "_graph_hints", lambda uid, m: [])
    monkeypatch.setattr(sim_mod, "PREDICTION_MIN_CONFIANCE", 0.30)

    res = simulate("moise", hypothesis={"metrique": "cpu_pct", "valeur": 99.0})
    assert res["ok"]
    assert not any(e["kind"] == "predire" for e in res["timeline"])
    assert any(e["kind"] == "ignoree" for e in res["timeline"])
