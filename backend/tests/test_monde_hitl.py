"""File HITL : imaginer, approuver (écritures), refuser."""

from __future__ import annotations

from world.monde import Action, Atom, assemble
from world.monde_hitl import clear_proposals, decide_proposal, list_proposals, submit_action


def setup_function():
    from world.monde_hitl import set_queue_backend

    set_queue_backend("memory")
    clear_proposals()


def _writers():
    calls: list[tuple] = []

    def add_instance(user_id, element, set_name, *a, **k):
        calls.append(("add_instance", user_id, element, set_name))
        return {"ok": True}

    def add_subset(user_id, child, parent):
        calls.append(("add_subset", user_id, child, parent))
        return {"ok": True}

    def add_negative(user_id, kind, left, right):
        calls.append(("add_negative", kind, left, right))
        return {"ok": True}

    def add_pair(user_id, rel, left, right):
        calls.append(("add_pair", rel, left, right))
        return {"ok": True}

    def delete_instance(*a, **k):
        return {"ok": True}

    def delete_subset(*a, **k):
        return {"ok": True}

    def delete_pair(*a, **k):
        return {"ok": True}

    return calls, {
        "add_instance": add_instance,
        "add_subset": add_subset,
        "add_negative": add_negative,
        "add_pair": add_pair,
        "delete_instance": delete_instance,
        "delete_subset": delete_subset,
        "delete_pair": delete_pair,
    }


def test_submit_queues_and_reject_drops():
    monde = assemble(graph={"instances": {("platon", "humain")}})
    action = Action(
        "classer",
        preconditions=(Atom("symbolic", "in", ("platon", "humain")),),
        add=(Atom("symbolic", "subset", ("humain", "mortel")),),
    )
    queued = submit_action("default", action, monde)
    assert queued["ok"] and queued["queued"] and queued["statut"] == "pending"
    assert "humain ⊆ mortel" in queued["proposal"]["summary"]
    assert "platon ∈ humain" in queued["proposal"]["summary"]
    listed = list_proposals("default")
    assert listed["count"] == 1
    rejected = decide_proposal("default", queued["proposal"]["id"], accept=False)
    assert rejected["statut"] == "rejected"
    assert list_proposals("default")["count"] == 0


def test_accept_uses_write_path():
    monde = assemble(graph={"instances": {("platon", "humain")}})
    action = Action(
        "classer",
        add=(Atom("symbolic", "subset", ("humain", "mortel")),),
    )
    queued = submit_action("ada", action, monde)
    calls, writers = _writers()
    accepted = decide_proposal(
        "ada", queued["proposal"]["id"], accept=True, writers=writers
    )
    assert accepted["ok"] and accepted["statut"] == "accepted"
    assert ("add_subset", "ada", "humain", "mortel") in calls
    assert list_proposals("ada")["count"] == 0


def test_imagine_refuses_contradiction_so_nothing_is_queued():
    monde = assemble(graph={"instances": {("platon", "humain")}})
    action = Action(
        "nier",
        add=(Atom("symbolic", "not_in", ("platon", "humain")),),
    )
    queued = submit_action("ada", action, monde)
    assert queued["ok"] is False and queued["queued"] is False
    assert list_proposals("ada")["count"] == 0


def test_accept_blocks_when_live_graph_would_contradict(monkeypatch):
    monde = assemble(graph={"instances": set()})
    action = Action(
        "poser",
        add=(Atom("symbolic", "in", ("socrate", "humain")),),
    )
    queued = submit_action("ada", action, monde)
    assert queued["queued"] is True

    def live(_uid):
        return {
            "subsets": {("humain", "mortel")},
            "instances": set(),
            "set_ops": set(),
            "decls": set(),
            "pairs": set(),
            "rules": set(),
            "negatives": {("not_instance", "socrate", "mortel")},
        }

    monkeypatch.setattr("core.relations_graph.get_full_graph", live)
    calls, writers = _writers()
    refused = decide_proposal(
        "ada", queued["proposal"]["id"], accept=True, writers=writers
    )
    assert refused["ok"] is False and refused["refused"] is True
    assert calls == []
    assert list_proposals("ada")["count"] == 1


def test_prediction_is_stored_in_memory_fallback():
    from world.monde_hitl import _fetch, set_queue_backend

    set_queue_backend("memory")
    monde = assemble(graph={"subsets": {("humain", "mortel")}})
    action = Action("classer", add=(Atom("symbolic", "in", ("platon", "humain")),))
    queued = submit_action("pred-u", action, monde)
    assert queued["store"] == "memory"
    pred = queued["proposal"]["prediction"]
    assert pred["expected_add"][0]["args"] == ["platon", "humain"]
    assert ["platon", "mortel"] in [a["args"] for a in pred["expected_derived"]]
    assert _fetch(queued["proposal"]["id"])["prediction"] == pred
    listed = list_proposals("pred-u")["data"][0]
    assert listed["prediction"] == pred
    assert "Je m'attends à" in listed["summary"]


def test_postgres_error_falls_back_to_memory_with_prediction(monkeypatch):
    import world.monde_hitl as hitl

    hitl.set_queue_backend("auto")

    def boom():
        raise RuntimeError("pas de Postgres")

    monkeypatch.setattr(hitl, "_pg_conn", boom)
    action = Action("classer", add=(Atom("symbolic", "subset", ("humain", "mortel")),))
    queued = submit_action("pred-fb", action, assemble())
    assert queued["store"] == "memory"
    assert hitl._fetch(queued["proposal"]["id"])["prediction"]["basis"] == "prior"
    hitl.set_queue_backend("memory")


def test_insert_writes_prediction_column(monkeypatch):
    import json

    import world.monde_hitl as hitl

    seen = {}

    class Conn:
        def execute(self, sql, params=None):
            seen["sql"], seen["params"] = sql, params
            return self

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    hitl.set_queue_backend("auto")
    monkeypatch.setattr(hitl, "_pg_conn", lambda: Conn())
    action = Action("classer", add=(Atom("symbolic", "subset", ("humain", "mortel")),))
    queued = submit_action("pred-sql", action, assemble())
    hitl.set_queue_backend("memory")
    assert queued["store"] == "postgres"
    cols = hitl._COLS
    assert "prediction = EXCLUDED.prediction" in seen["sql"]
    assert len(seen["params"]) == len(cols)
    stored = json.loads(seen["params"][cols.index("prediction")])
    assert stored["action"] == "classer"


def test_row_without_prediction_reads_as_none():
    from world.monde_hitl import _row_to_entry

    row = {"id": "x", "user_id": "u", "statut": "pending", "name": "n", "created_at": "t"}
    assert _row_to_entry(row)["prediction"] is None
