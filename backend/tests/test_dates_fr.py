"""Phase 1 — p1-dates : extraction de dates FR et intégration à REMEMBER."""

from datetime import datetime

import pytest

from input.dates_fr import extract_date, strip_date_expr
from input.parse_guard import correct_intent

NOW = datetime(2026, 11, 21, 14, 30, 0)  # samedi


def test_hier():
    iso, expr = extract_date("dauphin mange poisson hier", NOW)
    assert iso == "2026-11-20T00:00:00"
    assert expr == "hier"


def test_avant_hier():
    iso, _ = extract_date("panne detectee avant-hier", NOW)
    assert iso == "2026-11-19T00:00:00"


def test_ce_matin():
    iso, _ = extract_date("serveur instable ce matin", NOW)
    assert iso == "2026-11-21T08:00:00"


def test_date_fixe_sans_annee():
    iso, expr = extract_date("projet rendu le 12 mars", NOW)
    assert iso == "2026-03-12T00:00:00"
    assert expr == "12 mars"


def test_date_fixe_avec_annee():
    iso, _ = extract_date("lancement le 5 janvier 2025", NOW)
    assert iso == "2025-01-05T00:00:00"


def test_jour_dernier():
    iso, expr = extract_date("lundi dernier reunion equipe", NOW)
    assert iso == "2026-11-16T00:00:00"  # lundi précédent (5 jours avant)
    assert expr == "lundi dernier"


def test_sans_date():
    assert extract_date("note tous les dauphins", NOW) == (None, None)
    assert extract_date("", NOW) == (None, None)


def test_strip_date_expr_retire_la_preposition():
    assert strip_date_expr("projet rendu le 12 mars", "12 mars") == "projet rendu"
    assert strip_date_expr("dauphin mange poisson hier", "hier") == "dauphin mange poisson"


def test_remember_avec_hier_pose_valid_from():
    """Critère de fin Phase 1 : « note que … hier » → valid_from daté, contenu nettoyé."""
    intent, out = correct_intent(
        "note que dauphin mange poisson hier", "CHITCHAT", {"user_id": "moise"}
    )
    assert intent == "REMEMBER"
    assert out["content"] == "dauphin mange poisson"
    assert out["valid_from"].startswith(str(datetime.now().year))


def test_remember_sans_date_n_a_pas_de_valid_from():
    intent, out = correct_intent(
        "note que les dauphins sont des mammifères", "CHITCHAT", {"user_id": "moise"}
    )
    assert intent == "REMEMBER"
    assert "valid_from" not in out


def test_valid_from_passe_le_routage():
    from core.replies import prepare_args
    from core.route_task import route_task

    intent, out = correct_intent(
        "note que dauphin mange poisson hier", "CHITCHAT", {"user_id": "moise"}
    )
    decision = route_task(intent, out)
    assert decision["ok"] is True
    args = prepare_args(decision["task"], decision["args"])
    assert "valid_from" in args
    assert args["content"] == "dauphin mange poisson"
