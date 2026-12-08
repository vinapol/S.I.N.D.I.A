"""Tranchage conversationnel : garde-fou + tool resolve_conflict (sans DB réelle)."""

from __future__ import annotations

import input.narrate as n
import memory.conflicts as conflicts_mod
from input.parse_guard import correct_intent
from memory.conflicts import resolve_conflict

# Source externe : multi-appartenance user↔user n'est plus un conflit ;
# le tranchage cible surtout les faits web/doc concurrents.
MAMMI = {"id": "f1", "content": "les penguins sont des mammifères", "source": "web", "confiance": 1.0}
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


# ------------------------------------------------------------- dettes a & b

def test_corrige_sans_conflit_enregistre(monkeypatch):
    """Dette a : « je corrige : … » sans conflit en attente enregistre le fait."""
    appels = []

    def fake_create(content, tags, user_id, **kw):
        appels.append((content, tags, user_id))
        return {"ok": True, "data": [{"content": content}]}

    monkeypatch.setattr("memory.create_memory.create_memory", fake_create)
    monkeypatch.setattr(
        conflicts_mod, "get_connection", FakePool([], None, []),
    )
    res = resolve_conflict("moise", "je corrige : j'habite à Toulouse", mode="retire")
    assert res["ok"] is True
    assert res["enregistre"] == "j'habite à Toulouse"
    assert appels == [("j'habite à Toulouse", ["correction"], "moise")]


def test_c_est_faux_sans_conflit_enregistre(monkeypatch):
    monkeypatch.setattr(
        "memory.create_memory.create_memory",
        lambda content, tags, user_id, **kw: {"ok": True, "data": [{"content": content}]},
    )
    monkeypatch.setattr(
        conflicts_mod, "get_connection", FakePool([], None, []),
    )
    res = resolve_conflict(
        "moise", "c'est faux, les penguins sont des oiseaux", mode="retire"
    )
    assert res["ok"] is True
    assert res["enregistre"] == "les penguins sont des oiseaux"


def test_garde_sans_conflit_nenregistre_pas(monkeypatch):
    """« garde X » sans conflit n'affirme rien : message d'attente conservé."""
    appels = []

    def fake_create(content, tags, user_id, **kw):
        appels.append(content)
        return {"ok": True, "data": []}

    monkeypatch.setattr("memory.create_memory.create_memory", fake_create)
    monkeypatch.setattr(
        conflicts_mod, "get_connection", FakePool([], None, []),
    )
    res = resolve_conflict("moise", "garde les oiseaux", mode="garde")
    assert res["ok"] is False and "aucun conflit" in res["error"]
    assert appels == []


def test_annule_sans_conflit_nenregistre_pas(monkeypatch):
    """« annule X » / « rétracte X » n'affirment rien → rien à enregistrer."""
    appels = []

    def fake_create(content, tags, user_id, **kw):
        appels.append(content)
        return {"ok": True, "data": []}

    monkeypatch.setattr("memory.create_memory.create_memory", fake_create)
    monkeypatch.setattr(
        conflicts_mod, "get_connection", FakePool([], None, []),
    )
    res = resolve_conflict("moise", "annule : j'habite à Lyon", mode="retire")
    assert res["ok"] is False
    assert appels == []


def test_narration_enregistre_sans_conflit():
    res = {"ok": True, "enregistre": "j'habite à Toulouse"}
    out = n.narrate("je corrige : j'habite à Toulouse", task="resolve_conflict", result=res)
    assert out == "Enregistré : « j'habite à Toulouse »."


class _SpyConn:
    """Connexion qui trace les UPDATE relation_candidates (dette b)."""

    def __init__(self, winners, rivaux):
        self.winners = winners
        self.rivaux = rivaux
        self.execs = []

    def execute(self, query, params=()):
        q = query.lower()
        self.execs.append((q, params))
        if "select id, content, user_id, source" in q:
            return FakeCursor(self.winners)
        if "select" in q and "from facts" in q:
            return FakeCursor(self.rivaux)
        return FakeCursor([])

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_resolve_fact_retracte_candidates_du_perdant(monkeypatch):
    """Dette b : le perdant rétracté ne laisse plus de candidates pending."""
    conn = _SpyConn([{"id": "f2", "content": OISEAU["content"], "source": "user"}], [MAMMI])
    monkeypatch.setattr(conflicts_mod, "get_connection", lambda: conn)
    res = conflicts_mod.resolve_fact("moise", "f2")
    assert res["ok"] is True
    assert "les penguins sont des mammifères" in res["data"]["retractes_contents"]
    cand = [(q, p) for q, p in conn.execs if "relation_candidates" in q]
    assert len(cand) == 1
    q, p = cand[0]
    assert "rejected" in q
    assert "f1" in [str(x) for x in p]
