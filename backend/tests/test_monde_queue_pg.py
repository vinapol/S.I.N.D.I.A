"""Persistance Postgres de la file. Sauté si le serveur est absent."""

from __future__ import annotations

import os
import socket
from urllib.parse import urlparse

import pytest

from world.monde import Action, Atom, assemble
from world.monde_hitl import (
    clear_proposals,
    decide_proposal,
    forget_memory,
    list_proposals,
    set_queue_backend,
    submit_action,
)


def _postgres_up() -> bool:
    url = os.getenv(
        "DATABASE_URL", "postgresql://sindia:sindia@127.0.0.1:5433/sindia"
    )
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 5432
    try:
        with socket.create_connection((host, port), 0.3):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(
    not _postgres_up(),
    reason="requires_postgres: Postgres indisponible",
)


def test_pending_proposal_survives_memory_reset():
    set_queue_backend("auto")
    clear_proposals()
    uid = "monde-queue-pg"
    monde = assemble(graph={"instances": {("platon", "humain")}})
    action = Action(
        "classer",
        add=(Atom("symbolic", "subset", ("humain", "mortel")),),
    )
    queued = submit_action(uid, action, monde)
    assert queued["ok"] and queued.get("store") == "postgres"
    pid = queued["proposal"]["id"]
    forget_memory()
    listed = list_proposals(uid)
    assert any(row["id"] == pid for row in listed["data"])
    row = next(r for r in listed["data"] if r["id"] == pid)
    assert row["prediction"]["action"] == "classer"
    assert row["prediction"]["expected_add"][0]["args"] == ["humain", "mortel"]
    # rejet pour ne pas laisser la ligne (et sans écriture graphe)
    decided = decide_proposal(uid, pid, accept=False)
    assert decided["statut"] == "rejected"
    assert list_proposals(uid)["count"] == 0
    set_queue_backend("memory")
