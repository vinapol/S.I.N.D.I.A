"""A2 — intention SELF_WEAKNESSES (lucidité, registre + limites connues)."""

from __future__ import annotations

import pytest

import self_improve.config as cfg
import self_improve.weaknesses as weak
from core.dispatch import dispatch
from input.parse_guard import fast_path


UID = "test-self-weak-chat"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    weak.set_backend("memory")
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    cfg.refresh()
    yield
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_route_faiblesses():
    hit = fast_path("Quelles sont tes faiblesses actuelles ?")
    assert hit is not None
    assert hit[0] == "SELF_WEAKNESSES"

    hit2 = fast_path("tes limites")
    assert hit2 is not None
    assert hit2[0] == "SELF_WEAKNESSES"

    # 1re personne : ne doit pas capturer
    assert fast_path("Quelles sont mes faiblesses ?") is None
    assert fast_path("mes faiblesses actuelles") is None


def test_reponse_registre_vide_sans_deni(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = dispatch(
        "SELF_WEAKNESSES",
        {"user_id": UID, "text": "Quelles sont tes faiblesses ?"},
        message="Quelles sont tes faiblesses ?",
    )
    reply = (out.get("reply") or "").casefold()
    assert "aucune faiblesse" not in reply
    assert "registre" in reply
    assert "auto-amélioration" in reply
    assert "3b" in reply or "ocr" in reply


def test_reponse_liste_registre():
    created = weak.create_faiblesse(
        UID,
        module="recall",
        symptom="oublis sur faits récents",
        frequency=2.5,
        impact=0.6,
        statut="ouverte",
    )
    assert created["ok"] is True

    out = dispatch(
        "SELF_WEAKNESSES",
        {"user_id": UID},
        message="Quelles sont tes faiblesses ?",
    )
    reply = out.get("reply") or ""
    assert "recall" in reply
    assert "oublis" in reply.casefold()
    assert "Auto-amélioration" in reply
    assert "aucune faiblesse" not in reply.casefold()
