"""Renommage de symbole dans le graphe de relations (UI Phase 6).

`rename_symbol` met à jour le symbole partout où il apparaît (8 tables de
relations), via norm_symbol comme toute écriture du graphe. Collision
d'unicité → tout annulé (all-or-nothing).
"""

from __future__ import annotations

import pytest

import memory.relations_manage as rm
from memory.relations_manage import rename_symbol


@pytest.fixture(autouse=True)
def _branche_pg(monkeypatch):
    """Ces tests visent la branche Postgres (FakeConn) : backend forcé.

    (Le .env du backend peut activer Neo4j — les tests du graphe
    renommé côté Neo4j vivent dans test_graph_neo4j.py.)
    """
    monkeypatch.setenv("RELATIONS_BACKEND", "postgres")


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows
        self.rowcount = 0

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeCursorCount(_FakeCursor):
    def __init__(self, rows, rowcount=0):
        super().__init__(rows)
        self.rowcount = rowcount


class _FakeConn:
    """UPDATE renvoie rowcount=1 sauf collision sur 'relation_pairs.rel_name'."""

    def __init__(self, collision_table: str | None = None, collision_col: str | None = None):
        self.collision = (collision_table, collision_col) if collision_table else None
        self.updates: list[tuple[str, str]] = []
        self.committed = False
        self.rolled = False

    def execute(self, q, p=()):
        q = q.lower()
        for table, cols in rm._REL_SYMBOL_COLS:
            for col in cols:
                if f"update {table} set {col} = " in q:
                    self.updates.append((table, col))
                    if self.collision == (table, col):
                        raise Exception("duplicate key value violates unique constraint")
                    return _FakeCursorCount([], 1)
        return _FakeCursor([])

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled = True

    def close(self):
        pass


def test_rename_sur_le_meme_symbol_erreur(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(rm, "get_connection", lambda: conn)
    res = rename_symbol("moise", "équidé", "Equidés")
    assert res["ok"] is False
    assert "identique" in res["error"]


def test_rename_fait_les_updates_une_fois_par_colonne(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(rm, "get_connection", lambda: conn)
    res = rename_symbol("moise", "equidea", "equide")
    assert res["ok"] is True
    n_cols = sum(len(cols) for _, cols in rm._REL_SYMBOL_COLS)
    assert len(conn.updates) == n_cols
    assert conn.committed is True
    # rien sur relation_candidates : les candidates ne sont pas le graphe
    assert not any(t == "relation_candidates" for t, _ in conn.updates)


def test_rename_collision_annule_tout(monkeypatch):
    conn = _FakeConn("relation_pairs", "rel_name")
    monkeypatch.setattr(rm, "get_connection", lambda: conn)
    res = rename_symbol("moise", "chien", "chat")
    assert res["ok"] is False
    assert "collision" in res["error"]
    assert conn.rolled is True


def test_rename_absent_du_graphe(monkeypatch):
    class _Cmd(_FakeConn):
        def execute(self, q, p=()):
            r = super().execute(q, p)
            r.rowcount = 0
            return r

    conn = _Cmd()
    monkeypatch.setattr(rm, "get_connection", lambda: conn)
    res = rename_symbol("moise", "inconnu", "autre")
    assert res["ok"] is False
    assert "absent" in res["error"]
