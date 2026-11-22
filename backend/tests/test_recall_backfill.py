"""Backfill d'horodatage des faits RAG (Phase 6) : recall_memory + narration.

Les hits Qdrant ne portent aucun horodatage : sans backfill SQL, la narration
sort « date inconnue » et les plages (« ce matin ») ne filtrent pas. Les
« fantômes » (points Qdrant d'un fait rétracté/disparu de SQL) sont élagués.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import memory.recall_memory as rm


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, q, p=()):
        return _FakeCursor(self._rows)

    def close(self):
        pass


NOW = datetime.now().replace(microsecond=0)


def test_backfill_complete_et_elague(monkeypatch):
    now = datetime.now()
    rows = [
        {"id": "a", "content": "x", "tags": [], "user_id": "moise", "score": 0.9},
        # fantôme : en Qdrant mais rétracté en SQL
        {
            "id": "ghost", "content": "x", "tags": [], "user_id": "moise",
            "score": 0.8,
        },
    ]
    sql_rows = [
        {
            "id": "a", "created_at": NOW - timedelta(days=3),
            "updated_at": NOW, "source": "capteur:machine", "confiance": 1.0,
            "valid_until": None,
        },
        {
            "id": "ghost", "created_at": NOW - timedelta(days=9),
            "updated_at": NOW - timedelta(days=9), "source": "user",
            "confiance": 1.0, "valid_until": NOW - timedelta(hours=1),
        },
    ]
    monkeypatch.setattr(rm, "get_connection", lambda: _FakeConn(sql_rows))
    rm._backfill_horodatage(rows)

    assert [r["id"] for r in rows] == ["a"]  # fantôme élagué
    a = rows[0]
    assert a["updated_at"] == NOW
    assert a["source"] == "capteur:machine"
    assert a["confiance"] == 1.0


def test_backfill_inconnu_elague(monkeypatch):
    rows = [{"id": "orphelin", "content": "x"}]
    monkeypatch.setattr(rm, "get_connection", lambda: _FakeConn([]))
    rm._backfill_horodatage(rows)
    assert rows == []  # disparu de SQL → pas vivant
