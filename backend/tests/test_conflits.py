"""Phase 2 — conflits et révision de croyances (sans DB réelle)."""

from datetime import datetime

import pytest

import memory.conflicts as conflicts_mod
from memory.conflicts import (
    _conflict_between,
    detect_and_mark,
    filter_winners,
    find_rivals,
    resolve_fact,
    signature,
)


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """Routage par contenu SQL : SELECT des rivaux, SELECT du gagnant, UPDATE."""

    def __init__(self, rivals=None, winner=None):
        self.rivals = rivals or []
        self.winner = winner
        self.queries: list[tuple[str, tuple]] = []
        self.committed = False
        self.rolled_back = False

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        if "SELECT id, content, user_id, source" in query:
            return FakeCursor([self.winner] if self.winner else [])
        if "SELECT" in query.upper() and "FROM facts" in query:
            return FakeCursor(self.rivals)
        return FakeCursor([])

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


# ---------------------------------------------------------------- signatures

def test_signature_copule_appartenance_est_un():
    """Article indéfini → appartenance (`est_un`), pas attribut à valeur unique."""
    assert signature("les dauphins sont des poissons") == {
        "sujet": "dauphin", "verbe": "est_un", "objet": "poisson", "polarite": True,
    }
    assert signature("Paris est une ville") == {
        "sujet": "paris", "verbe": "est_un", "objet": "ville", "polarite": True,
    }


def test_signature_copule_attribut_est():
    """Sans article / article défini → attribut (`est`), ex. langage / port / la X."""
    assert signature("mon langage préféré est TypeScript") == {
        "sujet": "mon langage prefere", "verbe": "est",
        "objet": "typescript", "polarite": True,
    }
    assert signature("le port est 8000")["verbe"] == "est"
    # I3 — « le/la/les » = attribut exclusif (pas multi-appartenance).
    assert signature("Paris est la capitale") == {
        "sujet": "paris", "verbe": "est", "objet": "capitale", "polarite": True,
    }
    assert signature("Paris n'est pas la capitale") == {
        "sujet": "paris", "verbe": "est", "objet": "capitale", "polarite": False,
    }
    assert signature("mon langage préféré est le python")["verbe"] == "est"
    assert signature("mon langage préféré est le rust")["verbe"] == "est"


def test_signature_negation_copule():
    assert signature("les dauphins ne sont pas des poissons") == {
        "sujet": "dauphin", "verbe": "est_un", "objet": "poisson", "polarite": False,
    }
    assert signature("Paris n'est pas une ville") == {
        "sujet": "paris", "verbe": "est_un", "objet": "ville", "polarite": False,
    }


def test_signature_negation_verbale_sans_article():
    assert signature("les dauphins ne mangent pas de poisson") == {
        "sujet": "dauphin", "verbe": "mange", "objet": "poisson", "polarite": False,
    }


def test_signature_verbe_plein():
    assert signature("dauphin mange poisson") == {
        "sujet": "dauphin", "verbe": "mange", "objet": "poisson", "polarite": True,
    }


def test_signature_differend_explicite():
    sig = signature("poisson ≠ mammifère")
    assert sig["polarite"] is False
    assert sig["sujet"] == "poisson" and sig["objet"] == "mammifere"


def test_signature_none_sur_texte_non_structure():
    assert signature("bonjour comment vas tu") is None
    assert signature("") is None


# ---------------------------------------------------------------- rivalité

def test_conflit_polarite_opposee_meme_triplet():
    assert _conflict_between(
        signature("dauphin mange poisson"),
        signature("les dauphins ne mangent pas de poisson"),
    )


def test_pas_de_conflit_appartenance_objets_differents():
    """Ville + capitale (2.4) : multi-appartenance user↔user autorisée."""
    assert not _conflict_between(
        signature("Paris est une ville"),
        signature("Paris est une capitale"),
        source_a="user",
        source_b="user",
    )
    assert not _conflict_between(
        signature("les dauphins sont des poissons"),
        signature("les dauphins sont des mammifères"),
        source_a="user",
        source_b="user",
    )


def test_conflit_appartenance_polarite_opposee():
    assert _conflict_between(
        signature("Paris est une ville"),
        signature("Paris n'est pas une ville"),
    )
    assert _conflict_between(
        signature("Paris est la capitale"),
        signature("Paris n'est pas la capitale"),
    )


def test_conflit_attribut_le_x_entre_faits_user():
    """I3 — « est le python » vs « est le rust » : conflit même user↔user."""
    assert _conflict_between(
        signature("mon langage préféré est le python"),
        signature("mon langage préféré est le rust"),
        source_a="user",
        source_b="user",
    )


def test_source_absente_traitee_comme_externe():
    """I2 — source None/vide n'est pas « user » : conflit d'appartenance."""
    assert _conflict_between(
        signature("les dauphins sont des mammifères"),
        signature("les dauphins sont des poissons"),
        source_a="user",
        source_b=None,
    )
    assert _conflict_between(
        signature("les dauphins sont des mammifères"),
        signature("les dauphins sont des poissons"),
        source_a="",
        source_b="user",
    )


def test_conflit_appartenance_si_source_externe():
    """User vs web/doc : objets différents → conflit (anti-poison RAG)."""
    assert _conflict_between(
        signature("les dauphins sont des mammifères"),
        signature("les dauphins sont des poissons"),
        source_a="user",
        source_b="doc:encyclo.txt",
    )
    assert _conflict_between(
        signature("les dauphins sont des mammifères"),
        signature("les dauphins sont des poissons"),
        source_a="web",
        source_b="user",
    )


def test_conflit_attribut_objets_differents():
    """Langage préféré TypeScript vs Python (2.1) : toujours un rival."""
    assert _conflict_between(
        signature("mon langage préféré est TypeScript"),
        signature("mon langage préféré est Python"),
    )


def test_pas_de_conflit_verbes_pleins_objets_differents():
    assert not _conflict_between(
        signature("dauphin mange poisson"),
        signature("dauphin mange calamar"),
    )


def test_pas_de_conflit_sujets_differents():
    assert not _conflict_between(
        signature("dauphin mange poisson"),
        signature("truite mange poisson"),
    )


# ---------------------------------------------------------------- écriture

def test_detect_and_mark_marque_nouveau_et_rivaux():
    """Attribut à valeur unique : TypeScript vs Python marque les deux."""
    rival = {"id": "r1", "content": "mon langage préféré est TypeScript",
             "source": "user", "confiance": 1.0}
    conn = FakeConn(rivals=[rival])
    out = detect_and_mark(conn, "moise", "mon langage préféré est Python", "n1")
    assert [r["id"] for r in out] == ["r1"]
    update_sql, update_params = conn.queries[-1]
    assert "conflit = TRUE" in update_sql
    assert {"n1", "r1"} <= set(update_params[0])


def test_detect_and_mark_appartenance_multi_sans_rival():
    """Dauphins poissons puis mammifères (user↔user) : pas de marquage."""
    rival = {"id": "r1", "content": "les dauphins sont des poissons",
             "source": "user", "confiance": 1.0}
    conn = FakeConn(rivals=[rival])
    assert detect_and_mark(
        conn, "moise", "les dauphins sont des mammifères", "n1", source="user"
    ) == []


def test_detect_and_mark_appartenance_vs_web():
    rival = {"id": "r1", "content": "les dauphins sont des poissons",
             "source": "web", "confiance": 0.6}
    conn = FakeConn(rivals=[rival])
    out = detect_and_mark(
        conn, "moise", "les dauphins sont des mammifères", "n1", source="user"
    )
    assert [r["id"] for r in out] == ["r1"]


def test_detect_and_mark_ne_branche_rien_si_pas_de_rival():
    conn = FakeConn(rivals=[])
    assert detect_and_mark(conn, "moise", "dauphin mange calamar", "n1") == []


def test_find_rivals_exclut_le_fait_lui_meme():
    lui = {"id": "n1", "content": "dauphin mange poisson",
           "source": "user", "confiance": 1.0}
    conn = FakeConn(rivals=[lui])
    out = find_rivals(conn, "moise", "dauphin mange poisson", exclude_id="n1")
    assert out == []


# ---------------------------------------------------------------- lecture

def test_filter_winners_garde_la_meilleure_confiance():
    rows = [
        {"id": "a", "content": "mon langage préféré est TypeScript",
         "source": "web", "confiance": 0.6, "updated_at": datetime(2026, 11, 21, 10)},
        {"id": "b", "content": "mon langage préféré est Python",
         "source": "user", "confiance": 1.0, "updated_at": datetime(2026, 11, 20, 10)},
    ]
    out = filter_winners(rows)
    assert len(out) == 1
    assert out[0]["id"] == "b"


def test_filter_winners_garde_appartenances_multiples():
    rows = [
        {"id": "a", "content": "Paris est une ville",
         "source": "user", "confiance": 1.0, "updated_at": datetime(2026, 11, 20)},
        {"id": "b", "content": "Paris est une capitale",
         "source": "user", "confiance": 1.0, "updated_at": datetime(2026, 11, 21)},
    ]
    out = filter_winners(rows)
    assert {r["id"] for r in out} == {"a", "b"}


def test_appartenance_sans_source_traitee_externe():
    """I2 — sans source explicite, multi-appartenance → conflit."""
    assert _conflict_between(
        signature("Paris est une ville"),
        signature("Paris est une capitale"),
    )


def test_filter_winners_recence_degage_sinon():
    rows = [
        {"id": "a", "content": "le port est 8000", "source": "user",
         "confiance": 1.0, "updated_at": datetime(2026, 11, 20)},
        {"id": "b", "content": "le port est 8080", "source": "user",
         "confiance": 1.0, "updated_at": datetime(2026, 11, 21)},
    ]
    out = filter_winners(rows)
    assert [r["id"] for r in out] == ["b"]


def test_filter_winners_sans_conflit_ne_touche_rien():
    rows = [{"id": "a", "content": "dauphin mange poisson", "source": "user",
             "confiance": 1.0, "updated_at": datetime.now()}]
    assert filter_winners(rows) == rows


# ---------------------------------------------------------------- trancher

def test_resolve_fact_retracte_les_perdants_et_baisse_la_source():
    winner = {"id": "g1", "content": "mon langage préféré est Python",
              "user_id": "moise", "source": "user"}
    losera = {"id": "p1", "content": "mon langage préféré est TypeScript",
              "user_id": "moise", "valid_from": datetime(2026, 11, 1),
              "valid_until": None, "source": "web", "confiance": 0.6}
    loserb = {"id": "p2", "content": "mon langage préféré n'est pas Python",
              "user_id": "moise", "valid_from": datetime(2026, 11, 2),
              "valid_until": None, "source": "web", "confiance": 0.6}
    conn = FakeConn(rivals=[losera, loserb], winner=winner)
    orig = conflicts_mod.get_connection
    conflicts_mod.get_connection = lambda: conn
    try:
        rep = resolve_fact("moise", "g1")
    finally:
        conflicts_mod.get_connection = orig
    assert rep["ok"] is True
    assert rep["data"]["gagnant"] == "g1"
    assert rep["data"]["retractes"] == ["p1", "p2"]
    sqls = [q for q, _ in conn.queries]
    assert any("valid_until = CURRENT_TIMESTAMP" in s for s in sqls)
    assert any("conflit = FALSE" in s for s in sqls)
    assert any("GREATEST(0.0, confiance - 0.05)" in s for s in sqls)
    assert conn.committed is True


def test_resolve_fact_inconnu():
    conn = FakeConn(rivals=[], winner=None)
    orig = conflicts_mod.get_connection
    conflicts_mod.get_connection = lambda: conn
    try:
        rep = resolve_fact("moise", "zzz")
    finally:
        conflicts_mod.get_connection = orig
    assert rep["ok"] is False
    assert rep["error"] == "fait introuvable"
