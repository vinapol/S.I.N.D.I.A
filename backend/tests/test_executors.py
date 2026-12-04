"""Exécuteurs : mockés, jamais de kill, monde = état observé."""

from __future__ import annotations

from world.executors import apply_renice, execute_and_verify, known_executors
from world.monde import Action, Atom, assemble
from world.monde_hitl import clear_proposals, decide_proposal, set_queue_backend, submit_action
from world.plan_actions import action_for_goal


def setup_function():
    set_queue_backend("memory")
    clear_proposals()


def _writers():
    def ok(*_a, **_k):
        return {"ok": True}

    return {name: ok for name in (
        "add_instance", "add_subset", "add_negative", "add_pair",
        "delete_instance", "delete_subset", "delete_pair",
    )}


def test_registry_covers_planner_actions():
    names = set(known_executors())
    for action in (
        "verifier_batterie",
        "reduire_cpu",
        "reduire_ram",
        "traiter_mails",
        "explorer_code",
    ):
        assert action in names


def test_renice_refuses_pid_one():
    try:
        apply_renice({"pid": 1, "name": "init"})
        raised = False
    except RuntimeError:
        raised = True
    assert raised


def test_source_never_kills():
    from pathlib import Path

    import world.executors as ex

    text = Path(ex.__file__).read_text(encoding="utf-8")
    assert ".kill(" not in text
    assert ".terminate(" not in text


def test_cpu_lists_process_then_keeps_observed(monkeypatch):
    monkeypatch.setattr(
        "world.executors.pick_cpu_target",
        lambda: {"pid": 4242, "name": "chrome", "cpu": 90.0, "nice": 0, "new_nice": 5},
    )
    calls = {"n": 0}

    def snap():
        calls["n"] += 1
        cpu = 91 if calls["n"] == 1 else 88
        return {"machine.cpu_pct": cpu, "machine.ram_pct": 40}

    monkeypatch.setattr("world.executors.read_sysmon", snap)
    seen = []

    def fake_renice(target):
        seen.append(dict(target))
        return {"pid": 4242, "name": "chrome", "old_nice": 0, "new_nice": 5}

    monkeypatch.setattr("world.executors.apply_renice", fake_renice)
    monde = assemble(
        digital={
            "slots": {
                "machine.cpu_pct": {"id": "machine.cpu_pct", "value": 95, "confidence": 1}
            }
        }
    )
    action = action_for_goal("baisser le cpu", "organisation")
    queued = submit_action("u", action, monde)
    summary = queued["proposal"]["summary"]
    assert "chrome" in summary and "pid 4242" in summary
    assert "Aucun processus n'est tué" in summary
    decided = decide_proposal("u", queued["proposal"]["id"], accept=True, writers=_writers())
    assert seen and seen[0]["pid"] == 4242
    outcome = decided["outcome"]
    assert outcome["status"] == "partial"
    assert outcome["real"] is True
    assert outcome["run"]["killed"] is False
    observed = outcome["applied_observed"]
    assert observed[0]["slot"] == "machine.cpu_pct"
    assert observed[0]["value"] == "88"


def test_battery_is_model_only(monkeypatch):
    called = {"renice": 0}
    monkeypatch.setattr(
        "world.executors.apply_renice",
        lambda _t: called.__setitem__("renice", called["renice"] + 1),
    )
    monde = assemble(
        digital={
            "slots": {
                "machine.battery_pct": {
                    "id": "machine.battery_pct",
                    "value": 40,
                    "confidence": 1,
                }
            }
        }
    )
    action = action_for_goal("vérifier la batterie", "organisation")
    queued = submit_action("u", action, monde)
    assert queued["proposal"]["execution"]["model_only"] is True
    assert "Aucune commande" in queued["proposal"]["summary"]
    decided = decide_proposal("u", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "model_only"
    assert decided["outcome"]["applied_observed"] == []
    assert called["renice"] == 0


def test_mail_labels_only_listed_messages(monkeypatch):
    monkeypatch.setattr(
        "world.executors._list_utiles",
        lambda _uid: {
            "ok": True,
            "data": [
                {
                    "guess": "utile",
                    "gmail_id": "m1",
                    "from_addr": "facturation@client.fr",
                    "subject": "Facture mars",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "world.executors._mail_brief",
        lambda _uid: {"utile": 0},
    )
    marked: list[str] = []
    monkeypatch.setattr(
        "world.executors._mark_utile",
        lambda mid: marked.append(mid) or {"ok": True},
    )
    monde = assemble(
        digital={
            "slots": {
                "mail.utile_pending": {
                    "id": "mail.utile_pending",
                    "value": 2,
                    "confidence": 1,
                }
            }
        }
    )
    action = Action(
        "traiter_mails",
        preconditions=(
            Atom("digital", "slot", ("mail.utile_pending",), "0", cmp="gt"),
        ),
        add=(Atom("digital", "slot", ("mail.utile_pending",), "0"),),
    )
    queued = submit_action("u", action, monde)
    assert "Facture mars" in queued["proposal"]["summary"]
    assert "m1" in queued["proposal"]["summary"]
    decided = decide_proposal("u", queued["proposal"]["id"], accept=True, writers=_writers())
    assert marked == ["m1"]
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["applied_observed"][0]["value"] == "0"


def test_reject_does_not_run(monkeypatch):
    monkeypatch.setattr(
        "world.executors.pick_cpu_target",
        lambda: {"pid": 7, "name": "chrome", "cpu": 1, "nice": 0, "new_nice": 5},
    )
    monkeypatch.setattr(
        "world.executors.read_sysmon",
        lambda: {"machine.cpu_pct": 91, "machine.ram_pct": 10},
    )
    ran = {"n": 0}
    monkeypatch.setattr(
        "world.executors.apply_renice",
        lambda _t: ran.__setitem__("n", ran["n"] + 1),
    )
    monde = assemble(
        digital={
            "slots": {
                "machine.cpu_pct": {"id": "machine.cpu_pct", "value": 95, "confidence": 1}
            }
        }
    )
    action = action_for_goal("cpu élevé", "organisation")
    queued = submit_action("u", action, monde)
    decide_proposal("u", queued["proposal"]["id"], accept=False, writers=_writers())
    assert ran["n"] == 0


def test_explore_starts_only_on_approve(monkeypatch):
    state = {"active": False, "targets": ["backend"]}

    def status():
        return {"ok": True, "active": state["active"], "targets": state["targets"]}

    def start(targets=None):
        assert targets == ["backend"]
        state["active"] = True
        return {"ok": True, "active": True}

    monkeypatch.setattr("world.executors._explore_status", status)
    monkeypatch.setattr("world.executors._explore_start", start)
    monde = assemble()
    action = action_for_goal("explorer le code", "code")
    queued = submit_action("u", action, monde)
    assert state["active"] is False
    assert "exploration.engine.start()" in queued["proposal"]["summary"]
    decided = decide_proposal("u", queued["proposal"]["id"], accept=True, writers=_writers())
    assert state["active"] is True
    assert decided["outcome"]["status"] == "success"


def test_ram_collects_only_in_process(monkeypatch):
    monkeypatch.setattr(
        "world.executors.read_sysmon",
        lambda: {"machine.cpu_pct": 10, "machine.ram_pct": 92},
    )
    monkeypatch.setattr("world.executors.gc.collect", lambda: 3)
    monde = assemble(
        digital={
            "slots": {
                "machine.ram_pct": {"id": "machine.ram_pct", "value": 95, "confidence": 1}
            }
        }
    )
    action = action_for_goal("libérer la mémoire vive", "organisation")
    queued = submit_action("u", action, monde)
    assert "Aucun kill" in queued["proposal"]["summary"]
    assert "SINDIA" in queued["proposal"]["summary"]
    decided = decide_proposal("u", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "failed"
    ram = next(
        row for row in decided["outcome"]["applied_observed"] if row["slot"] == "machine.ram_pct"
    )
    assert ram["value"] == "92"
