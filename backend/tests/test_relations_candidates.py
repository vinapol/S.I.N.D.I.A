"""Auto-alimentation du graphe : extraction + file de validation (sans DB réelle)."""

from datetime import datetime

import pytest

import memory.relations_candidates as rc


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.queries: list[tuple[str, tuple]] = []
        self.committed = False

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        q = " ".join(str(query).split()).upper()
        if "COUNT(*)" in q and "OVER" not in q:
            return FakeCursor([{"n": len(self.rows)}])
        return FakeCursor(self.rows)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        pass


# ---------------------------------------------------------------- extraction

def test_extract_subset_de_copule_plurielle():
    assert rc.extract_candidates("les dauphins sont des poissons") == [
        {"kind": "subset", "gauche": "dauphin", "rel": "", "droite": "poisson"}
    ]


def test_extract_instance_de_copule_singuliere():
    assert rc.extract_candidates("le canari est un oiseau") == [
        {"kind": "instance", "gauche": "canari", "rel": "", "droite": "oiseau"}
    ]


def test_extract_pair_de_verbe_plein():
    assert rc.extract_candidates("dauphin mange poisson") == [
        {"kind": "pair", "gauche": "dauphin", "rel": "mange", "droite": "poisson"}
    ]


def test_extraction_negation_et_texte_non_structure_ne_proposent_rien():
    assert rc.extract_candidates("les dauphins ne mangent pas de poisson") == []
    assert rc.extract_candidates("bonjour comment vas tu") == []
    assert rc.extract_candidates("") == []


# ---------------------------------------------------------------- proposal

def test_propose_candidates_insere_et_retourne_les_ids(monkeypatch):
    conn = FakeConn(rows=[{"id": "c1", "support": 1}])
    out = rc.propose_candidates(conn, "moise", "f1", "les dauphins sont des poissons")
    assert len(out) == 1
    assert out[0]["id"] == "c1"
    insert_sql, insert_params = conn.queries[0]
    assert "relation_candidates" in insert_sql and "DO UPDATE" in insert_sql
    assert insert_params[0] == "moise"
    assert insert_params[1] == "subset"
    assert insert_params[5] == "f1"


def test_propose_candidates_doublon_sans_returning(monkeypatch):
    # WHERE statut=pending échoue (ex. ligne absente) → pas de RETURNING
    conn = FakeConn(rows=[])
    out = rc.propose_candidates(conn, "moise", "f1", "dauphin mange poisson")
    assert out == []


# ---------------------------------------------------------------- décision

@pytest.fixture
def store_fake(monkeypatch):
    calls = {}

    def fake(kind):
        def _add(user_id, a, b=None, rel=None, **kwargs):
            calls["kind"] = kind
            calls["user_id"] = user_id
            calls["a"] = a
            calls["b"] = b
            calls["rel"] = rel
            calls["kwargs"] = kwargs
            return {"ok": True, "relation": kind}
        return _add

    monkeypatch.setattr(rc, "add_subset", fake("subset"))
    monkeypatch.setattr(rc, "add_instance", fake("instance"))
    monkeypatch.setattr(
        rc, "add_pair",
        lambda user_id, rel_name, left_el, right_el: fake("pair")(
            user_id, left_el, right_el, rel_name
        ),
    )
    return calls


def test_accept_instance_garde_media(monkeypatch, store_fake):
    row = {
        "id": "c-vis",
        "user_id": "moise",
        "kind": "instance",
        "gauche": "objet_abc",
        "rel": "",
        "droite": "verre",
        "statut": "pending",
        "fact_id": None,
        "source": "vision:verre",
        "media_uri": "/media/vision/moise/x.jpg",
        "obs_id": "obs-1",
    }
    conn = FakeConn(rows=[row])
    monkeypatch.setattr(rc, "get_connection", lambda: conn)
    rep = rc.decide_candidate("moise", "c-vis", accept=True)
    assert rep["ok"] is True
    assert store_fake["kind"] == "instance"
    assert store_fake["a"] == "objet_abc"
    assert store_fake["b"] == "verre"
    assert store_fake["kwargs"].get("media_uri") == "/media/vision/moise/x.jpg"
    assert store_fake["kwargs"].get("obs_id") == "obs-1"
    assert rep["data"]["media_uri"] == "/media/vision/moise/x.jpg"


def test_media_from_tags():
    m, o = rc.media_from_tags(["vision", "media:/media/x.jpg", "obs:abc"])
    assert m == "/media/x.jpg"
    assert o == "abc"


WELL = {
    "id": "c9", "user_id": "moise", "kind": "subset",
    "gauche": "dauphin", "rel": "", "droite": "poisson", "statut": "pending",
}


def test_accept_ecrit_dans_le_graphe(monkeypatch, store_fake):
    conn = FakeConn(rows=[WELL])
    monkeypatch.setattr(rc, "get_connection", lambda: conn)
    rep = rc.decide_candidate("moise", "c9", accept=True)
    assert rep["ok"] is True
    assert rep["data"]["statut"] == "accepted"
    assert store_fake["kind"] == "subset"
    assert store_fake["user_id"] == "moise"
    assert store_fake["a"] == "dauphin" and store_fake["b"] == "poisson"
    assert conn.committed is True


def test_reject_ne_touche_pas_le_graphe(monkeypatch, store_fake):
    conn = FakeConn(rows=[WELL])
    monkeypatch.setattr(rc, "get_connection", lambda: conn)
    rep = rc.decide_candidate("moise", "c9", accept=False)
    assert rep["ok"] is True
    assert rep["data"]["statut"] == "rejected"
    assert store_fake == {}


def test_decide_candidate_deja_tranchee_refuse(monkeypatch, store_fake):
    conn = FakeConn(rows=[{**WELL, "statut": "accepted"}])
    monkeypatch.setattr(rc, "get_connection", lambda: conn)
    rep = rc.decide_candidate("moise", "c9", accept=True)
    assert rep["ok"] is False
    assert "déjà tranchée" in rep["error"]


def test_decide_candidate_inconnue(monkeypatch, store_fake):
    monkeypatch.setattr(rc, "get_connection", lambda: FakeConn(rows=[]))
    rep = rc.decide_candidate("moise", "zzz", accept=True)
    assert rep["ok"] is False


# ---------------------------------------------------------------- lecture

def test_list_candidates_rejette_statut_invalide():
    assert rc.list_candidates("moise", statut="nimporte")["ok"] is False


def test_list_candidates_serialize(monkeypatch):
    conn = FakeConn(rows=[
        {
            "id": "c9", "user_id": "moise", "kind": "pair",
            "gauche": "dauphin", "rel": "mange", "droite": "poisson",
            "statut": "pending", "fact_id": "f1",
            "source": "user", "created_at": datetime(2026, 11, 21, 12),
            "decided_at": None,
        }
    ])
    monkeypatch.setattr(rc, "get_connection", lambda: conn)
    rep = rc.list_candidates("moise")
    assert rep["ok"] is True
    assert rep["total"] == 1
    assert rep["limit"] == 50
    assert rep["offset"] == 0
    row = rep["data"][0]
    assert row["id"] == "c9"
    assert row["fact_id"] == "f1"
    assert row["created_at"] == "2026-11-21T12:00:00"
    assert row["decided_at"] is None
