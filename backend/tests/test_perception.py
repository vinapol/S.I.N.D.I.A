"""Phase 3 — perception : seuils déclaratifs, bord montant, jobs (sans psutil/LLM)."""

from datetime import datetime, timedelta

import pytest

import perception.engine as engine

SNAPSHOT_OK = {
    "ok": True,
    "cpu_pct": 12.0,
    "ram_pct": 54.0,
    "swap_pct": 3.0,
    "disk_pct": 61.0,
    "load5": 0.7,
}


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
        return FakeCursor(self.rows)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        pass


# ---------------------------------------------------------------- seuils

def test_anomalies_de_vide_si_tout_normal():
    assert engine.anomalies_de(SNAPSHOT_OK) == []


def test_anomalies_de_ram_et_disk_au_dessus_des_seuils():
    snap = {**SNAPSHOT_OK, "ram_pct": 93.4, "disk_pct": 97.2}
    out = engine.anomalies_de(snap)
    metriques = {a["metrique"] for a in out}
    assert metriques == {"ram_pct", "disk_pct"}
    ram = next(a for a in out if a["metrique"] == "ram_pct")
    assert ram["valeur"] == 93.4 and ram["seuil"] == 90.0


def test_anomalies_de_seuils_surcharges():
    out = engine.anomalies_de(SNAPSHOT_OK, seuils={"cpu_pct": 5.0})
    assert [a["metrique"] for a in out] == ["cpu_pct"]


def test_anomalies_de_metrique_absente_du_snapshot_ne_rame_pas():
    assert engine.anomalies_de({"ok": True}) == []


# ---------------------------------------------------------------- job

NOW = datetime(2026, 11, 21, 14, 0, 0)


def test_job_est_du():
    job_courte = {"active": True, "intervalle_s": 60, "dernier_run": NOW - timedelta(seconds=120)}
    assert engine.job_est_du(job_courte, NOW) is True
    job_recent = {"active": True, "intervalle_s": 300, "dernier_run": NOW - timedelta(seconds=60)}
    assert engine.job_est_du(job_recent, NOW) is False
    job_desactive = {"active": False, "intervalle_s": 10, "dernier_run": NOW - timedelta(hours=1)}
    assert engine.job_est_du(job_desactive, NOW) is False
    job_vierge = {"active": True, "intervalle_s": 300, "dernier_run": None}
    assert engine.job_est_du(job_vierge, NOW) is True


# ---------------------------------------------------------------- capteur

@pytest.fixture
def capteur_env(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr(engine, "get_connection", lambda: conn)
    evenements = []

    # Phase 8 : anomalie → événement (table events)
    def fake_create_event(contenu, user_id, source, tags=None, conn=None, **kw):
        evenements.append({
            "contenu": contenu, "user_id": user_id, "source": source,
            "tags": tags, "conn": conn, **kw,
        })
        return {"ok": True, "data": {"id": "event-1", "created_at": ""}}

    monkeypatch.setattr(engine, "create_event", fake_create_event)
    # toute anomalie est « nouvelle » (bord montant testé à part)
    monkeypatch.setattr(engine, "anomalie_nouvelle", lambda *a: True)
    return conn, evenements


def test_collect_machine_normal_ecrit_mesures_sans_evenement(capteur_env):
    conn, evenements = capteur_env
    rep = engine.collect_machine("moise", snapshot_fn=lambda: SNAPSHOT_OK)
    assert rep["ok"] is True
    assert rep["anomalies"] == []
    assert evenements == []
    inserts = [q for q, _ in conn.queries if "INSERT INTO mesures (" in q]
    assert len(inserts) == len(engine._METRIQUES)


def test_collect_machine_anomalie_ecrit_un_evenement_capteur(capteur_env):
    conn, evenements = capteur_env
    snap = {**SNAPSHOT_OK, "ram_pct": 96.0}
    rep = engine.collect_machine("moise", snapshot_fn=lambda: snap)
    assert len(rep["anomalies"]) == 1
    assert rep["anomalies"][0]["metrique"] == "ram_pct"
    assert len(evenements) == 1
    assert evenements[0]["source"] == "capteur:machine"
    # événements système : jamais dans l'espace de l'utilisateur (recall personnel)
    assert evenements[0]["user_id"] == engine.SYSTEM_USER_ID
    assert evenements[0]["user_id"] != "moise"
    assert "ram_pct" in evenements[0]["contenu"]
    assert "perception" in evenements[0]["tags"]
    assert evenements[0]["metrique"] == "ram_pct"
    assert evenements[0]["seuil"] == 90.0
    # transaction partagée avec la collecte (conn du caller)
    assert evenements[0]["conn"] is conn


def test_collect_machine_bord_montant_pas_de_spam(monkeypatch):
    """Anomalie déjà signalée au tour précédent → pas de nouvel événement."""
    conn = FakeConn()
    monkeypatch.setattr(engine, "get_connection", lambda: conn)
    evenements = []
    monkeypatch.setattr(
        engine, "create_event",
        lambda *a, **k: evenements.append(k) or {"ok": True, "data": {"id": "e"}},
    )
    # mesure précédente déjà en anomalie → anomalie_nouvelle = False
    monkeypatch.setattr(engine, "anomalie_nouvelle", lambda *a: False)
    snap = {**SNAPSHOT_OK, "ram_pct": 96.0}
    rep = engine.collect_machine("moise", snapshot_fn=lambda: snap)
    assert rep["anomalies"] != []      # anomalie constatée
    assert evenements == []            # mais pas écrite deux fois


def test_snapshot_en_echec_ne_leve_pas():
    rep = engine.collect_machine("moise", snapshot_fn=lambda: {"ok": False, "error": "psutil KO"})
    assert rep["ok"] is False
    assert "psutil KO" in rep["error"]
