"""Phase 10 — tests déterministes consolidation (hors DB réelle)."""

from __future__ import annotations

import json

import memory.consolidation as consol


def test_normalize_fact_key_compresse_et_casefold():
    assert consol.normalize_fact_key("  Les  Chats  ") == "les chats"
    assert consol.normalize_fact_key("LES chats") == consol.normalize_fact_key(
        "les   chats"
    )


def test_group_exact_duplicates():
    facts = [
        {"id": "1", "content": "A mange B", "confiance": 0.5},
        {"id": "2", "content": "a  mange  b", "confiance": 0.9},
        {"id": "3", "content": "autre", "confiance": 0.5},
    ]
    groups = consol.group_exact_duplicates(facts)
    assert len(groups) == 1
    assert {f["id"] for f in groups[0]} == {"1", "2"}


def test_pick_dedup_keepers_prefere_confiance():
    group = [
        {"id": "old", "content": "x", "confiance": 0.4, "created_at": "2020"},
        {"id": "new", "content": "x", "confiance": 0.9, "created_at": "2021"},
    ]
    keep, losers = consol.pick_dedup_keepers(group)
    assert keep["id"] == "new"
    assert [l["id"] for l in losers] == ["old"]


def test_count_relation_supports_subset():
    facts = [
        {"content": "les chats sont des mammiferes"},
        {"content": "les chats sont des mammiferes"},
        {"content": "les chats sont des mammiferes"},
        {"content": "le soleil est jaune"},
    ]
    c = consol.count_relation_supports(facts)
    # Au moins une clé vue 3 fois
    assert any(v >= 3 for v in c.values())


def test_noncanonical_symbols():
    pairs = consol.noncanonical_symbols({"Chats", "chat", "Équidé"})
    # Chats → chat ; Équidé → equide ; chat déjà canonique
    mapping = dict(pairs)
    assert mapping.get("Chats") == "chat"
    assert "chat" not in mapping
    assert mapping.get("Équidé") == "equide"


class _FakeCursor:
    def __init__(self, result):
        self._result = result

    def fetchone(self):
        return self._result

    def fetchall(self):
        return self._result if isinstance(self._result, list) else []


class FakeConn:
    """Conn minimale : file fetchone pour SELECT/RETURNING ; le reste ignore."""

    def __init__(self, fetchone_queue=None):
        self.executed: list[tuple] = []
        self._one = list(fetchone_queue or [])
        self.committed = False
        self.closed = False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        sql_l = " ".join(sql.lower().split())
        if sql_l.startswith("select") or " returning " in f" {sql_l} ":
            res = self._one.pop(0) if self._one else None
            return _FakeCursor(res)
        return _FakeCursor(None)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def test_decide_reject_archive(monkeypatch):
    prop = {
        "id": "p1",
        "kind": "dedup_retract",
        "payload": {"retract_ids": ["a"], "keep_id": "b"},
        "statut": "pending",
    }
    c = FakeConn(fetchone_queue=[prop, None])
    monkeypatch.setattr(consol, "get_connection", lambda: c)
    res = consol.decide_proposal("moise", "p1", accept=False)
    assert res["ok"] is True
    assert res["statut"] == "rejected"
    assert c.committed


def test_decide_accept_dedup_retract(monkeypatch):
    prop = {
        "id": "p1",
        "kind": "dedup_retract",
        "payload": {"retract_ids": ["loser-1"], "keep_id": "keep"},
        "statut": "pending",
    }
    c = FakeConn(fetchone_queue=[prop, None])
    monkeypatch.setattr(consol, "get_connection", lambda: c)
    monkeypatch.setattr(
        "memory.qdrant_store.delete_fact", lambda _fid: None, raising=False
    )
    res = consol.decide_proposal("moise", "p1", accept=True)
    assert res["ok"] is True
    assert res["statut"] == "accepted"
    assert res["applied"]["retracted"] == ["loser-1"]
    # Au moins un UPDATE facts
    assert any("UPDATE facts" in sql for sql, _ in c.executed)


def test_start_stop_status(tmp_path, monkeypatch):
    state_file = tmp_path / "consolidation_state.json"
    monkeypatch.setattr(consol, "_STATE_FILE", state_file)
    monkeypatch.setattr(consol, "_DATA_DIR", tmp_path)

    c = FakeConn(fetchone_queue=[{"n": 2}])
    monkeypatch.setattr(consol, "get_connection", lambda: c)

    st = consol.start(user_id="moise", interval_s=120)
    assert st["active"] is True
    assert st["interval_s"] == 120
    assert state_file.exists()

    st2 = consol.stop()
    assert st2["active"] is False
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert data["active"] is False
