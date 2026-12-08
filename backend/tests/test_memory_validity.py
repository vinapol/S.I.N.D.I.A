"""Phase 1 — faits datés : fenêtre de validité, source, confiance (sans DB réelle)."""

from datetime import datetime

import pytest

import memory.create_memory as create_memory_mod
import memory.manage as manage_mod


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """Se comportement requis par db.get_connection avec dict_row."""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.queries: list[tuple[str, tuple]] = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        return FakeCursor(self.rows)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


@pytest.fixture
def fake_conn(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr(manage_mod, "get_connection", lambda: conn)
    monkeypatch.setattr(create_memory_mod, "get_connection", lambda: conn)
    # Qdrant hors ligne : on neutralise le best-effort
    monkeypatch.setattr(manage_mod, "upsert_fact", lambda **kw: None, raising=False)
    monkeypatch.setattr(manage_mod, "delete_fact", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(create_memory_mod, "upsert_fact", lambda **kw: None, raising=False)
    return conn


NOW = datetime(2026, 11, 21, 12, 0, 0)


def test_list_facts_default_filters_alive_window(fake_conn):
    manage_mod.list_facts(user_id="moise")
    assert len(fake_conn.queries) == 1
    sql = fake_conn.queries[0][0]
    assert "valid_from <= CURRENT_TIMESTAMP" in sql
    assert "valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP" in sql


def test_list_facts_include_expired_removes_window(fake_conn):
    manage_mod.list_facts(user_id="moise", include_expired=True)
    sql = fake_conn.queries[0][0]
    assert "valid_from <= CURRENT_TIMESTAMP" not in sql


def test_list_facts_iso_serializes_dates(fake_conn):
    fake_conn.rows = [
        {
            "id": 7,
            "content": "dauphin mange poisson",
            "tags": ["faune"],
            "created_at": NOW,
            "updated_at": NOW,
            "user_id": "moise",
            "valid_from": NOW,
            "valid_until": None,
            "source": "user",
            "confiance": 1.0,
        }
    ]
    rep = manage_mod.list_facts(user_id="moise")
    fact = rep["data"][0]
    assert fact["id"] == "7"
    assert fact["created_at"] == NOW.isoformat()
    assert fact["valid_from"] == NOW.isoformat()
    assert fact["valid_until"] is None
    assert fact["source"] == "user"
    assert fact["tags"] == ["faune"]


def test_create_memory_defaults_source_and_confiance(fake_conn, monkeypatch):
    fake_conn.rows = [
        {"id": 1, "content": "test", "tags": [], "created_at": NOW,
         "user_id": "moise", "valid_from": NOW, "valid_until": None,
         "source": "user", "confiance": 1.0}
    ]
    # create_memory enchaîne ensure_table / graphe / candidats avant/après INSERT
    monkeypatch.setattr(create_memory_mod, "ensure_table", lambda conn: None)
    monkeypatch.setattr(create_memory_mod, "ensure_source", lambda *a, **k: None)
    monkeypatch.setattr(create_memory_mod, "detect_and_mark", lambda *a, **k: [])
    monkeypatch.setattr(
        create_memory_mod,
        "commit_graph_for_fact",
        lambda *a, **k: {"ok": True, "links": 0, "written": True},
    )
    monkeypatch.setattr(create_memory_mod, "propose_candidates", lambda *a, **k: [])
    rep = create_memory_mod.create_memory(
        content="test", tags=[], user_id="moise", channel="user"
    )
    assert rep["ok"] is True
    insert = next(
        (q for q in fake_conn.queries if "INSERT INTO facts" in q[0]),
        None,
    )
    assert insert is not None
    sql, params = insert
    assert "COALESCE(%s, CURRENT_TIMESTAMP)" in sql
    assert params[3] == "user"      # source via channel=user
    assert params[4] == 1.0         # confiance par défaut
    assert params[5] is None        # valid_from → now par SQL
    assert fake_conn.committed is True


def test_create_memory_rejects_confiance_out_of_bounds(fake_conn):
    rep = create_memory_mod.create_memory(
        content="x", tags=[], user_id="m", confiance=1.5, channel="user"
    )
    assert rep["ok"] is False
    assert fake_conn.queries == []
    rep = create_memory_mod.create_memory(
        content="x", tags=[], user_id="m", confiance=-0.1, channel="user"
    )
    assert rep["ok"] is False


def test_update_fact_rejects_confiance_out_of_bounds(fake_conn):
    rep = manage_mod.update_fact(user_id="m", fact_id="1", content="x", confiance=2.0)
    assert rep["ok"] is False
    assert fake_conn.queries == []


def test_update_fact_sets_valid_until_and_confiance(fake_conn):
    fake_conn.rows = [
        {"id": 1, "content": "x", "tags": [], "created_at": NOW, "updated_at": NOW,
         "user_id": "m", "valid_from": NOW, "valid_until": None,
         "source": "user", "confiance": 0.8}
    ]
    until = datetime(2026, 12, 1)
    rep = manage_mod.update_fact(user_id="m", fact_id="1", content="x",
                                 valid_until=until, confiance=0.8)
    assert rep["ok"] is True
    sql, params = fake_conn.queries[0]
    assert "valid_until = %s" in sql
    assert "confiance = %s" in sql
    assert until in params
    assert 0.8 in params


def test_update_fact_without_optionals_omits_set_clauses(fake_conn):
    fake_conn.rows = [
        {"id": 1, "content": "x", "tags": [], "created_at": NOW, "updated_at": NOW,
         "user_id": "m", "valid_from": NOW, "valid_until": None,
         "source": "user", "confiance": 1.0}
    ]
    rep = manage_mod.update_fact(user_id="m", fact_id="1", content="x")
    assert rep["ok"] is True
    sql = fake_conn.queries[0][0]
    assert "valid_until = %s" not in sql
    assert "confiance = %s" not in sql
