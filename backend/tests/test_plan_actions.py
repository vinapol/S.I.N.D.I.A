"""Le planificateur enfile une Action ; le scénario regex reste le repli."""

from __future__ import annotations

from world.monde import Atom, assemble
from world.monde_hitl import clear_proposals, list_proposals, set_queue_backend
from world.plan_actions import action_for_goal
from world import plan as wp


def setup_function():
    set_queue_backend("memory")
    clear_proposals()


def test_cpu_action_has_a_threshold():
    action = action_for_goal("baisser le cpu", "organisation")
    assert action is not None
    assert action.preconditions[0].cmp == "gt"
    assert action.preconditions[0].args == ("machine.cpu_pct",)
    assert action.preconditions[0].value == "80"
    assert action.add[0].value == "70"


def test_battery_and_mail_thresholds():
    battery = action_for_goal("vérifier la batterie", "organisation")
    assert battery is not None and battery.preconditions[0].cmp == "gt"
    mail = action_for_goal("rédiger un mail de relance", "mail")
    assert mail is not None and mail.preconditions[0].cmp == "gt"
    assert mail.preconditions[0].args == ("mail.utile_pending",)


def test_code_goal_is_queued_without_postgres():
    monde = assemble()
    res = wp.propose_plan("plan-user", "explorer le code python", monde)
    assert res["ok"] is True
    assert res["via"] == "action"
    assert res["proposal"]["name"] == "explorer_code"
    assert list_proposals("plan-user")["count"] == 1
    # rien n'est appliqué : la file reste pending
    assert res["proposal"]["statut"] == "pending"


def test_cpu_below_threshold_falls_back_without_queue():
    monde = assemble(
        digital={
            "slots": {
                "machine.cpu_pct": {
                    "id": "machine.cpu_pct",
                    "value": 10,
                    "confidence": 1,
                }
            }
        }
    )
    res = wp.propose_plan("plan-user", "baisser le cpu", monde)
    # précondition > 80 fausse : pas de popup, le plan regex échoue sans Postgres
    assert list_proposals("plan-user")["count"] == 0
    assert res["ok"] is False


def test_cpu_above_threshold_is_queued():
    monde = assemble(
        digital={
            "slots": {
                "machine.cpu_pct": {
                    "id": "machine.cpu_pct",
                    "value": 95,
                    "confidence": 1,
                }
            }
        }
    )
    res = wp.propose_plan("plan-user", "baisser le cpu", monde)
    assert res["ok"] is True and res["via"] == "action"
    pre = res["proposal"]["preconditions"][0]
    assert pre["cmp"] == "gt" and pre["value"] == "80"
    assert res["proposal"]["add"][0]["value"] == "70"
    assert list_proposals("plan-user")["data"][0]["statut"] == "pending"
    # le seuil n'a pas été appliqué tout seul
    assert monde.holds(Atom("digital", "slot", ("machine.cpu_pct",), "95"))
