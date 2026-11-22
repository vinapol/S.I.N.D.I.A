"""Tranchage conversationnel : garde-fou + tool resolve_conflict (sans DB réelle)."""

from __future__ import annotations

import memory.conflicts as conflicts_mod
from input.parse_guard import correct_intent
from memory.conflicts import resolve_conflict

MAMMI = {"id": "f1", "content": "les penguins sont des mammifères", "source": "user", "confiance": 1.0}
OISEAU = {"id": "f2", "content": "les penguins sont des oiseaux", "source": "user", "confiance": 1.0}


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """Routage SQL : SELECT conflits, SELECT gagnant, SELECT rivaux, UPDATE."""

    def __init__(self, conflits, gagnant, rivaux):
        self.conflits = conflits
        self.gagnant = gagnant
        self.rivaux = rivaux

    def execute(self, query, params=()):
        q = query.lower()
        if "conflit = true" in q:
            return FakeCursor(self.conflits)
        if "select id, content, user_id, source" in q:
            return FakeCursor([self.gagnant] if self.gagnant else [])
        if "select" in q and "from facts" in q:
            return FakeCursor(self.rivaux)
        return FakeCursor([])

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class FakePool:
    """Chaque get_connection() renvoie une conn neuve (comme la vraie)."""

    def __init__(self, conflits, gagnant, rivaux):
        self.conflits = conflits
        self.gagnant = gagnant
        self.rivaux = rivaux

    def __call__(self):
        return FakeConn(self.conflits, self.gagnant, self.rivaux)


def _brancher(monkeypatch, gagnant=MAMMI, rivaux=(MAMMI,)):
    monkeypatch.setattr(
        conflicts_mod, "get_connection",
        FakePool([MAMMI, OISEAU], gagnant, list(rivaux)),
    )


# ------------------------------------------------------------------ garde-fou

def test_guard_garde():
    i, p = correct_intent("garde les oiseaux", "CHITCHAT", {})
    assert i == "TRANCHER" and p["mode"] == "garde" and p["content"]


def test_guard_c_est_faux():
    i, p = correct_intent(
        "c'est faux, les penguins sont des oiseaux", "REMEMBER", {}
    )
    assert i == "TRANCHER" and p["mode"] == "retire"


def test_guard_note_que_reste_memoire():
    i, _ = correct_intent(
        "note que les chats sont des mammifères", "REMEMBER", {}
    )
    assert i == "REMEMBER"


def test_guard_negation_hallucinee():
    """Copule positive classée ASSERT_NEGATIVE par le LLM → chemin copule."""
    i, p = correct_intent(
        "les penguins sont des mammifères",
        "ASSERT_NEGATIVE",
        {"kind": "not_subset", "left_el": "penguin", "right_el": "mammal"},
    )
    assert i == "REMEMBER"
    assert p["content"] == "les penguins sont des mammifères"
    assert p.get("kind") is None and p.get("right_el") is None


# ---------------------------------------------------------------------- tool

def test_resolve_conflict_garde(monkeypatch):
    _brancher(monkeypatch, gagnant=OISEAU)
    res = resolve_conflict("moise", "garde les oiseaux", mode="garde")
    assert res["ok"] is True
    assert res["gagnant"] == "les penguins sont des oiseaux"
    assert res["retire"] == ["les penguins sont des mammifères"]


def test_resolve_conflict_retire(monkeypatch):
    _brancher(monkeypatch, gagnant=OISEAU, rivaux=[MAMMI])
    # « c'est faux, les penguins sont des mammifères » : mammifères repéré → perdant
    res = resolve_conflict(
        "moise", "c'est faux, les penguins sont des mammifères", mode="retire"
    )
    assert res["ok"] is True
    assert res["gagnant"] == "les penguins sont des oiseaux"
    assert res["retire"] == ["les penguins sont des mammifères"]


def test_resolve_conflict_sans_conflit(monkeypatch):
    monkeypatch.setattr(
        conflicts_mod, "get_connection", FakePool([], None, []),
    )
    res = resolve_conflict("moise", "garde les oiseaux", mode="garde")
    assert res["ok"] is False and "aucun conflit" in res["error"]


def test_resolve_conflict_ambigu(monkeypatch):
    _brancher(monkeypatch, gagnant=MAMMI)
    res = resolve_conflict("moise", "garde la loutre", mode="garde")
    assert res["ok"] is False and "dis lequel" in res["error"]
