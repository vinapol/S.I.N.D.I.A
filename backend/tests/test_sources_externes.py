"""Phase 9 — Tests des sources externes auditées (documents / web).

Couvre :
- Découpage déterministe des phrases (split_sentences).
- Lecture et dégradation de la confiance de la source (confiance_de_source, resolve_fact).
- Ingestion de texte brut (ingest_text) avec sourçage, déduplication et plafond.
- Rétroportage de fill_relations vers relation_candidates (pending, sans écriture directe).
- Endpoints API (/memory/ingest, /documents/{id}/ingest, upload avec ingestion).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

import memory.conflicts as conflicts_mod
from memory.conflicts import confiance_de_source, resolve_fact
from memory.external_sources import ingest_text, split_sentences
from tools.fill_relations import _persist


# ---------------------------------------------------------------- Découpage

def test_split_sentences_variations():
    texte = (
        "Les dauphins sont des mammifères. Félix est un chat !\n"
        "- Les oiseaux volent ?\n"
        "• Les poissons nagent.\n\n"
        "1.2\n"  # trop court / non phrase
        "Une dernière phrase sans ponctuation finale"
    )
    phrases = split_sentences(texte)
    assert "Les dauphins sont des mammifères." in phrases
    assert "Félix est un chat !" in phrases
    assert "Les oiseaux volent ?" in phrases
    assert "Les poissons nagent." in phrases
    assert "Une dernière phrase sans ponctuation finale" in phrases
    assert "1.2" not in phrases


def test_split_sentences_vide():
    assert split_sentences("") == []
    assert split_sentences("   \n\n  ---  ") == []


# ---------------------------------------------------------------- Confiance source

class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeSourcesConn:
    def __init__(self, sources_table: dict[str, float] | None = None):
        self.sources = dict(sources_table or {})
        self.queries: list[str] = []

    def execute(self, query: str, params: tuple = ()):
        self.queries.append(query)
        q_upper = query.upper()
        if "SELECT CONFIANCE FROM SOURCES" in q_upper:
            source = params[0] if params else ""
            if source in self.sources:
                return _FakeCursor([{"confiance": self.sources[source]}])
            return _FakeCursor([])
        if "UPDATE SOURCES" in q_upper:
            source = params[0] if params else ""
            if source in self.sources:
                self.sources[source] = max(0.0, self.sources[source] - 0.05)
            return _FakeCursor([])
        return _FakeCursor([])

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_confiance_de_source_defaut():
    conn = _FakeSourcesConn({})
    # Source inconnue -> 1.0 par défaut
    assert confiance_de_source(conn, "doc:inconnu.txt") == 1.0
    assert confiance_de_source(conn, "") == 1.0


def test_confiance_de_source_existante():
    conn = _FakeSourcesConn({"doc:rapport.pdf": 0.85, "web:wiki": 0.70})
    assert confiance_de_source(conn, "doc:rapport.pdf") == 0.85
    assert confiance_de_source(conn, "web:wiki") == 0.70


def test_tranchage_degrade_confiance_source_externe(monkeypatch):
    """Trancher en faveur d'un fait humain abaisse la confiance de la source concurrente."""
    winner = {"id": "w1", "content": "les dauphins sont des mammifères", "user_id": "moise", "source": "user"}
    loser = {"id": "l1", "content": "les dauphins sont des poissons", "user_id": "moise", "source": "doc:encyclo.txt"}

    class _SpyConn:
        def __init__(self):
            self.sources = {"doc:encyclo.txt": 1.0}
            self.execs = []
            self.committed = False

        def execute(self, q, p=()):
            self.execs.append((q, p))
            q_lower = q.lower()
            if "select id, content, user_id, source from facts" in q_lower:
                return _FakeCursor([winner])
            if "select id, content, user_id, valid_from" in q_lower:
                return _FakeCursor([loser])
            if "update sources" in q_lower:
                src = p[0]
                self.sources[src] = max(0.0, self.sources.get(src, 1.0) - 0.05)
                return _FakeCursor([])
            return _FakeCursor([])

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

        def close(self):
            pass

    conn = _SpyConn()
    monkeypatch.setattr(conflicts_mod, "get_connection", lambda: conn)

    res = resolve_fact("moise", "w1")
    assert res["ok"] is True
    assert res["data"]["gagnant"] == "w1"
    assert "l1" in res["data"]["retractes"]
    assert conn.sources["doc:encyclo.txt"] == pytest.approx(0.95)
    assert any("update sources" in q.lower() for q, _ in conn.execs)


# ---------------------------------------------------------------- Ingestion texte

def test_ingest_text_vide():
    assert ingest_text("moise", "") == {"ok": False, "error": "texte vide"}
    assert ingest_text("", "texte") == {"ok": False, "error": "user_id requis"}


def test_ingest_text_sourcage_et_deduplication(monkeypatch):
    """Vérifie le découpage, le passage de la source et la déduplication."""
    import memory.external_sources as es

    existing_db = ["les requins sont des poissons"]
    created_calls = []

    def fake_create_memory(content, tags, user_id, source="user", confiance=1.0, **kwargs):
        created_calls.append({"content": content, "source": source, "confiance": confiance})
        # Fait générant une candidate
        cands = ["c1"] if "dauphins" in content else []
        return {
            "ok": True,
            "data": {"id": f"fact_{len(created_calls)}", "content": content},
            "candidats": cands,
        }

    monkeypatch.setattr(es, "create_memory", fake_create_memory)
    # Mock DB pour simuler confiance source = 0.90 et existence préalable de requin
    fake_conn = MagicMock()
    fake_conn.execute.return_value.fetchall.return_value = [{"content": existing_db[0]}]
    fake_conn.execute.return_value.fetchone.return_value = {"confiance": 0.90}
    monkeypatch.setattr(es, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(es, "confiance_de_source", lambda conn, src: 0.90)

    texte = (
        "Les dauphins sont des mammifères.\n"
        "Les requins sont des poissons.\n"  # Déjà en DB -> ignoré
        "Les dauphins sont des mammifères.\n"  # Répété dans le batch -> ignoré
        "Les baleines sont des mammifères."
    )

    res = ingest_text(
        user_id="moise",
        texte=texte,
        source="doc:biologie.txt",
        titre="Biologie",
    )

    assert res["ok"] is True
    assert res["source"] == "doc:biologie.txt"
    assert res["confiance"] == 0.90
    assert res["total_phrases"] == 4
    assert res["faits_count"] == 2  # dauphins + baleines
    assert res["ignores_count"] == 2  # requin déjà présent + doublon dauphin
    assert res["candidates_count"] == 1  # candidate dauphin
    assert len(created_calls) == 2
    for call in created_calls:
        assert call["source"] == "doc:biologie.txt"
        assert call["confiance"] == 0.90


def test_ingest_text_cap_max_faits(monkeypatch):
    import memory.external_sources as es

    monkeypatch.setattr(
        es,
        "create_memory",
        lambda content, tags, user_id, **kw: {"ok": True, "data": {"content": content}},
    )
    monkeypatch.setattr(es, "get_connection", lambda: MagicMock())

    texte = "\n".join([f"Phrase numéro {i}." for i in range(10)])
    res = ingest_text("moise", texte, max_faits=3)
    assert res["ok"] is True
    assert res["faits_count"] == 3


# ---------------------------------------------------------------- fill_relations rétroporté

def test_fill_relations_persist_creates_candidates_pending():
    """Vérifie que _persist écrit dans relation_candidates (pending) et pas dans le graphe."""
    inserted = []

    class _FakeCandConn:
        def execute(self, q, p=()):
            if "INSERT INTO relation_candidates" in q:
                inserted.append(p)
                return _FakeCursor([{"id": f"cand_{len(inserted)}"}])
            return _FakeCursor([])

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    import tools.fill_relations as fr
    fr.get_connection = lambda: _FakeCandConn()

    extracted = {
        "subsets": [{"child": "chat", "parent": "felin"}],
        "instances": [{"element": "felix", "set_name": "chat"}],
        "pairs": [{"rel_name": "mange", "left_el": "chat", "right_el": "souris"}],
        "decls": [],
    }

    res = _persist("moise", extracted, source="web:https://example.com/bio")
    assert res["ok_count"] == 3
    assert res["error_count"] == 0
    assert len(inserted) == 3

    # Vérification des colonnes passées : user_id, kind, gauche, rel, droite, source
    kinds = [p[1] for p in inserted]
    assert kinds == ["subset", "instance", "pair"]
    sources = [p[5] for p in inserted]
    assert all(s == "web:https://example.com/bio" for s in sources)


# ---------------------------------------------------------------- Endpoints API

def test_api_memory_ingest(monkeypatch):
    import sys

    from auth.tokens import issue_token
    from fastapi.testclient import TestClient
    from main import app

    # `__init__` réexporte la fonction `memory_ingest` → pas `import module as …`
    mod = sys.modules["api.handlers.memory.memory_ingest"]
    monkeypatch.setattr(
        mod,
        "ingest_text",
        lambda user_id, texte, source="doc", titre=None, tags=None, max_faits=200: {
            "ok": True,
            "user_id": user_id,
            "source": source,
            "faits_count": 2,
        },
    )

    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {issue_token('moise', ttl_s=3600)}"})
    resp = client.post(
        "/memory/ingest",
        json={
            "text": "Les chats sont des félins. Félix est un chat.",
            "source": "doc:test.txt",
            "user_id": "moise",
            "title": "Test",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["source"] == "doc:test.txt"
    assert data["faits_count"] == 2


def test_api_documents_ingest(monkeypatch):
    import sys

    from auth.tokens import issue_token
    from fastapi.testclient import TestClient
    from main import app

    mod = sys.modules["api.handlers.documents.documents_ingest"]
    monkeypatch.setattr(
        mod,
        "read_document",
        lambda user_id, document_id: {
            "ok": True,
            "data": {
                "id": document_id,
                "title": "Bio",
                "filename": "bio.txt",
                "text_content": "Les oiseaux ont des plumes. Le moineau est un oiseau.",
            },
        },
    )
    monkeypatch.setattr(
        mod,
        "ingest_text",
        lambda user_id, texte, source="doc", titre=None, tags=None, max_faits=200: {
            "ok": True,
            "source": source,
            "faits_count": 2,
        },
    )

    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {issue_token('moise', ttl_s=3600)}"})
    resp = client.post("/documents/doc-123/ingest?user_id=moise")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["source"] == "doc:bio.txt"

