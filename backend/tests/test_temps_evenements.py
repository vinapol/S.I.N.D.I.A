"""Phase 8 — temps propre et événements.

Scénarios temporels joués via SINDIA_NOW (env) : aucun monkeypatch de
datetime. Événements (table séparée), dédoublonnage causal, rollup des
mesures et cloisonnement recall personnel / sindia-system.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import input.dates_fr as dates_fr
import input.narrate as narrate
import perception.engine as pengine
from causality.clock import HorlogeReelle
from memory.events import create_event, journal_events

T = datetime(2026, 11, 24, 12, 0, 0)
SINDIA_NOW = T.isoformat()


# ------------------------------------------------------------- temps propre

@pytest.fixture
def temps_fige(monkeypatch):
    monkeypatch.setenv("SINDIA_NOW", SINDIA_NOW)


def test_sindia_now_fige_extract_date(temps_fige):
    """« hier » résolu via le temps substitué — sans monkeypatch datetime."""
    iso, expr = dates_fr.extract_date("note que les hirondelles migrent hier")
    assert expr == "hier"
    assert iso is not None and iso.startswith("2026-11-23")


def test_sindia_now_invalide_ignore(monkeypatch):
    monkeypatch.setenv("SINDIA_NOW", "pas-une-date")
    iso, expr = dates_fr.extract_date("aujourd'hui")
    assert expr == "aujourd'hui"
    assert iso is not None  # retombé sur le temps réel, sans crash


def test_horloge_reelle_passe_par_le_temps_propre(temps_fige):
    assert HorlogeReelle().maintenant() == T


def test_recall_narration_scenario_il_y_a_2h(temps_fige):
    """Scénario « il y a 2 h » : événement à T-2h narré depuis SINDIA_NOW."""
    result = {
        "data": [
            {
                "content": "alarme : RAM saturée",
                "created_at": (T - timedelta(hours=2)).isoformat(),
                "updated_at": (T - timedelta(hours=2)).isoformat(),
            },
        ],
    }
    rep = narrate._recall_reply(None, result)  # now=None → horloge propre
    assert "alarme : RAM saturée" in rep
    assert "à 10h00" in rep  # 12h00 − 2h, horodatage relatif à SINDIA_NOW


def test_recall_hors_page_vide(temps_fige):
    """« hier » alors que le seul événement date de T-2h → plage vide dite."""
    result = {
        "data": [
            {
                "content": "alarme : RAM saturée",
                "created_at": (T - timedelta(hours=2)).isoformat(),
                "updated_at": None,
            },
        ],
    }
    rep = narrate._recall_reply("qu'as-tu retenu hier ?", result)
    assert rep == "Rien hier."


# ------------------------------------------------------- événements (memory)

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
        self.commit_count = 0

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        return FakeCursor(self.rows)

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        pass

    def close(self):
        pass


def test_create_event_par_conn_partagee():
    conn = FakeConn([{"id": "e-1", "created_at": T}])
    rep = create_event(
        contenu="alarme : RAM saturée", user_id="moise",
        source="inference:regle", tags=["causalite"], rule_id="r-1",
        conn=conn,
    )
    assert rep["ok"] is True
    assert rep["data"]["id"] == "e-1"
    (query, params), = conn.queries
    assert "INSERT INTO events" in query
    assert "moise" in params and "alarme : RAM saturée" in params
    assert "inference:regle" in params and "r-1" in params
    # conn fournie : PAS de commit ici (transaction partagée de l'appelant)
    assert conn.commit_count == 0


def test_create_event_propre_commite(monkeypatch):
    conn = FakeConn([{"id": "e-2", "created_at": T}])
    import memory.events as mem_events
    monkeypatch.setattr(mem_events, "get_connection", lambda: conn)
    rep = create_event(contenu="anomalie machine : cpu 95 %", user_id="sindia-system",
                       source="capteur:machine")
    assert rep["ok"] is True
    assert conn.commit_count == 1
    assert conn.queries[0][1][0] == "sindia-system"


def test_create_event_contenu_vide_rejete():
    rep = create_event(contenu="   ", user_id="moise", source="inference:regle")
    assert rep["ok"] is False and "contenu" in rep["error"]


def test_journal_events_mappage(monkeypatch):
    rows = [
        {
            "id": "e-1", "user_id": "moise", "contenu": "alarme : RAM saturée",
            "source": "inference:regle", "metrique": "ram_pct", "valeur": 95.0,
            "unite": "%", "seuil": 90.0, "rule_id": "11111111-1111-1111-1111-111111111111",
            "tags": ["causalite", "regle"], "created_at": T,
        },
    ]
    import memory.events as mem_events
    monkeypatch.setattr(mem_events, "get_connection", lambda: FakeConn(rows))
    out = journal_events("moise")
    assert out["ok"] and len(out["data"]) == 1
    e = out["data"][0]
    assert e["contenu"] == "alarme : RAM saturée"
    assert e["rule_id"] == "11111111-1111-1111-1111-111111111111"
    assert e["created_at"] == T.isoformat()


# ------------------------------------------------------------------- rollup

def test_purge_mesures_fait_rollup_puis_delete():
    conn = FakeConn()
    pengine.purge_mesures(conn, "moise", jours=7)
    assert len(conn.queries) == 2
    rollup, purge = conn.queries
    assert "INSERT INTO mesures_rollups" in rollup[0]
    assert "NOT EXISTS" in rollup[0]  # buckets déjà agrégés pas ré-agrégés
    assert "ON CONFLICT (user_id, metrique, bucket) DO NOTHING" in rollup[0]
    assert purge[1][:2] == ("moise", 7)
    assert "DELETE FROM mesures" in purge[0]
    # le delete ne coupe que plus vieux que le TTL
    assert "mesure_at < CURRENT_TIMESTAMP" in purge[0]


# ------------------------------------------------- cloisonnement des sources

def test_evenements_regles_habilles_pour_recall(monkeypatch):
    """Les événements d'un user (règles causales) remontent en recall."""
    import memory.recall_memory as rm
    events = [
        {
            "id": "e-1", "user_id": "moise", "contenu": "alarme : RAM saturée",
            "source": "inference:regle", "tags": ["causalite"],
            "created_at": (T - timedelta(hours=2)).isoformat(),
        },
    ]
    monkeypatch.setattr(rm, "journal_events",
                        lambda **kw: {"ok": True, "data": events})
    lignes = rm._evenements_rescents("moise")
    assert len(lignes) == 1
    assert lignes[0]["content"] == "alarme : RAM saturée"
    assert lignes[0]["evenement"] is True
    assert lignes[0]["created_at"] == (T - timedelta(hours=2)).isoformat()


def test_evenements_capteur_restent_hors_recall(monkeypatch):
    """journal_events filtre par user : les capteurs vivent sous
    sindia-system et n'apparaissent pas dans le recall de moise."""
    import memory.recall_memory as rm

    def fake_journal(user_id, limit=50):
        if user_id == "sindia-system":
            return {"ok": True, "data": [
                {"id": "e-9", "user_id": "sindia-system",
                 "contenu": "anomalie machine : cpu_pct = 95 %",
                 "source": "capteur:machine", "tags": ["perception"],
                 "created_at": T.isoformat()},
            ]}
        return {"ok": True, "data": []}  # moise : rien

    monkeypatch.setattr(rm, "journal_events", fake_journal)
    assert rm._evenements_rescents("moise") == []
    sys_lignes = rm._evenements_rescents("sindia-system")
    assert len(sys_lignes) == 1
    assert sys_lignes[0]["source"] == "capteur:machine"
