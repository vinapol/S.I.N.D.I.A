"""Le planificateur enfile une Action ; le scénario regex reste le repli."""

from __future__ import annotations

from world.monde import assemble
from world.monde_hitl import clear_proposals, list_proposals, set_queue_backend
from world.plan_actions import action_for_goal
from world import plan as wp


def setup_function():
    set_queue_backend("memory")
    clear_proposals()


def test_machine_metrics_are_not_actions():
    assert action_for_goal("baisser le cpu", "organisation") is None
    assert action_for_goal("vérifier la batterie", "organisation") is None
    res = wp.propose_plan("plan-user", "baisser le cpu", assemble())
    assert list_proposals("plan-user")["count"] == 0
    assert res["ok"] is False


def test_fact_and_mail_are_queued():
    fact = action_for_goal("retenir que Platon est un humain", "organisation")
    assert fact is not None and fact.name == "ajouter_fait"
    assert fact.add[0].pred == "in"
    mail = action_for_goal("classer les mails", "mail")
    assert mail is not None and mail.name == "classer_mails"
    assert mail.add[0].value == "guess:utile"
    archive = action_for_goal("archiver les courriels", "mail")
    assert archive is not None and archive.name == "archiver_mails"


def test_drafting_a_mail_stays_on_the_regex_path():
    assert action_for_goal("rédiger un mail de relance", "mail") is None


def test_code_goal_is_queued_without_postgres():
    monde = assemble()
    res = wp.propose_plan("plan-user", "explorer le code python", monde)
    assert res["ok"] is True
    assert res["via"] == "action"
    assert res["proposal"]["name"] == "explorer_code"
    assert list_proposals("plan-user")["count"] == 1
    assert res["proposal"]["statut"] == "pending"


def test_note_goal_names_the_file():
    action = action_for_goal("créer une note courses : lait", "organisation")
    assert action is not None
    assert action.name == "creer_note"
    assert action.add[0].args == ("courses.txt",)
    assert action.add[0].value == "lait"
