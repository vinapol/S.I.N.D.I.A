"""Phase 7 — candidates causales apprises des mesures (sans DB ni LLM)."""

from datetime import datetime, timedelta

import pytest

import causality.engine as engine
import causality.learn as learn
import perception.engine as pengine

NOW = datetime(2026, 11, 23, 10, 0, 0)
SEUILS = {"cpu_pct": 5.0, "ram_pct": 50.0, "swap_pct": 90.0, "disk_pct": 95.0}


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class SequenceConn:
    """Chaque exécution consomme la liste de lignes suivante."""

    def __init__(self, reponses=None):
        self.reponses = list(reponses or [])
        self.queries: list[tuple[str, tuple]] = []
        self.committed = 0
        self.closed = False

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        rows = self.reponses.pop(0) if self.reponses else []
        return FakeCursor(rows)

    def commit(self):
        self.committed += 1

    def rollback(self):
        pass

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def _etat_neuf_et_antispam_reset(monkeypatch):
    """Invite : l'état de processus (anti-spam intervalle) est isolé par test."""
    monkeypatch.setattr(learn, "_dernieres", {})


def mesure(metrique, anomalie, minutes):
    return {"metrique": metrique, "anomalie": anomalie,
            "mesure_at": NOW + timedelta(minutes=minutes)}


def serie(paires: list[tuple[str, bool, int]]) -> list[dict]:
    return [{"metrique": m, "anomalie": a, "mesure_at": NOW + timedelta(minutes=t)}
            for m, a, t in paires]


# ------------------------------------------------------------ bords montants

def test_bords_montants_détecte_les_passages_normal_anomalie():
    ms = serie([
        ("cpu_pct", False, 0), ("cpu_pct", True, 1), ("cpu_pct", True, 2),
        ("cpu_pct", False, 3), ("cpu_pct", True, 4),
    ])
    assert learn.bords_montants(ms) == [NOW + timedelta(minutes=1),
                                        NOW + timedelta(minutes=4)]


def test_bords_montants_anomalie_en_tete_de_fenetre_compte():
    ms = serie([("cpu_pct", True, 0), ("cpu_pct", True, 1)])
    assert learn.bords_montants(ms) == [NOW + timedelta(minutes=0)]


# ------------------------------------------------------------------ apparié

def test_apparier_premier_bord_dans_la_fenetre():
    bords_a = [NOW, NOW + timedelta(minutes=30)]
    bords_b = [NOW + timedelta(minutes=2), NOW + timedelta(minutes=29),
               NOW + timedelta(minutes=31)]
    occurrences, occasions, delai = learn.apparier(bords_a, bords_b, fenetre_s=600)
    assert (occurrences, occasions) == (2, 2)
    # délais observés : 2 min et 1 min → moyenne 90 s
    assert delai == 90.0


def test_apparier_hors_fenetre_ne_compte_pas():
    bords_a = [NOW]
    bords_b = [NOW + timedelta(seconds=901)]
    assert learn.apparier(bords_a, bords_b, fenetre_s=900) == (0, 1, 0.0)


def test_apparier_aucun_antecedent():
    assert learn.apparier([], [NOW], 900) == (0, 0, 0.0)


# ------------------------------------------------- candidats (logique pure)

def cpu_ram_provoquees() -> list[dict]:
    """3 occurrences : anomalie cpu → anomalie ram 2 min plus tard (taux 1.0)."""
    out = []
    for k in range(3):
        base = k * 20
        out += [
            ("cpu_pct", False, base), ("ram_pct", False, base),
            ("cpu_pct", True, base + 1), ("ram_pct", True, base + 3),
            ("cpu_pct", False, base + 5), ("ram_pct", False, base + 6),
        ]
    return serie(out)


def test_candidat_detecte_support_et_delai():
    cands = learn.candidats_depuis_mesures(cpu_ram_provoquees(), SEUILS,
                                           min_support=3, min_confiance=0.7,
                                           fenetre_s=600)
    cibles = [c for c in cands if (c["metrique_a"], c["metrique_b"]) ==
              ("cpu_pct", "ram_pct")]
    assert cibles, "la corrélation cpu → ram doit être proposée"
    c = cibles[0]
    assert c["occurrences"] == 3 and c["occasions"] == 3 and c["taux"] == 1.0
    assert c["delai_moyen_s"] == 120
    assert c["seuil_a"] == 5.0 and c["seuil_b"] == 50.0 and c["op"] == ">"


def test_candidat_sous_le_support_ne_sort_pas():
    out = learn.candidats_depuis_mesures(cpu_ram_provoquees(), SEUILS,
                                         min_support=4, min_confiance=0.7,
                                         fenetre_s=600)
    assert not [c for c in out if (c["metrique_a"], c["metrique_b"]) ==
                ("cpu_pct", "ram_pct")]


def test_candidat_trop_faible_taux_ne_sort_pas():
    # 2 occurrences confirmées sur 3 occasions → taux ~0,67 < 0,7
    lignes = []
    for k in range(3):
        base = k * 20
        lignes += [("cpu_pct", False, base), ("ram_pct", False, base),
                   ("cpu_pct", True, base + 1), ("cpu_pct", False, base + 5)]
        if k < 2:  # la 3e occasion (k=2) ne se confirme pas
            lignes += [("ram_pct", True, base + 3), ("ram_pct", False, base + 6)]
        else:
            lignes.append(("ram_pct", False, base + 6))
    out = learn.candidats_depuis_mesures(serie(lignes), SEUILS,
                                         min_support=2, min_confiance=0.7,
                                         fenetre_s=600)
    assert not [c for c in out if (c["metrique_a"], c["metrique_b"]) ==
                ("cpu_pct", "ram_pct")]


def test_paire_une_seule_metrique_exclue():
    ms = serie([("cpu_pct", False, 0), ("cpu_pct", True, 1),
                ("cpu_pct", False, 2), ("cpu_pct", True, 3)])
    assert learn.candidats_depuis_mesures(ms, SEUILS, min_support=2,
                                          min_confiance=0.5) == []


# ---------------------------------------------------------- observation (DB)

def test_observation_insere_la_candidate(monkeypatch):
    conn = SequenceConn([
        [mesure("cpu_pct", True, 0), mesure("ram_pct", True, 2)],  # mesures
        [],  # aucune candidate existante
        [{"id": "c-1"}],  # INSERT RETURNING
    ])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    monkeypatch.setattr(learn, "MIN_SUPPORT", 1)
    monkeypatch.setattr(learn, "MIN_CONFIANCE", 0.5)
    out = learn.observation("moise", seuils=SEUILS, now=NOW, force=True)
    assert out.get("ok") and len(out.get("proposees", [])) == 1
    prop = out["proposees"][0]
    assert (prop["metrique_a"], prop["metrique_b"]) == ("cpu_pct", "ram_pct")
    insert_sql, params = conn.queries[2]
    assert "causal_candidates" in insert_sql and "DO NOTHING" in insert_sql
    assert "learn:mesures" in insert_sql and len(params) == 12
    assert params[0] == "moise" and params[1] == "cpu_pct" and params[2] == "ram_pct"


def test_observation_paire_deja_connue_ne_repropose_pas(monkeypatch):
    conn = SequenceConn([
        [mesure("cpu_pct", True, 0), mesure("ram_pct", True, 2)],
        [{"metrique_a": "cpu_pct", "metrique_b": "ram_pct"}],  # déjà vue (quoi qu'il arrive)
    ])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    out = learn.observation("moise", seuils=SEUILS, now=NOW, force=True)
    assert out.get("ok") and out.get("proposees") == []
    assert all("INSERT INTO causal_candidates" not in q for q, _ in conn.queries)


def test_observation_antispam_intervalle(monkeypatch):
    conn = SequenceConn([[[], []]])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    monkeypatch.setattr(learn, "INTERVALLE_S", 3600)
    learn._dernieres["moise"] = NOW
    out = learn.observation("moise", seuils=SEUILS, now=NOW + timedelta(minutes=5))
    assert out.get("antispam") is True
    assert conn.queries == []


def test_observation_kill_switch(monkeypatch):
    monkeypatch.setattr(learn, "ACTIVE", False)
    out = learn.observation("moise", now=NOW)
    assert not out.get("ok") and "désactivé" in out.get("error", "")


def test_observation_defensif(monkeypatch):
    def boom():
        raise RuntimeError("panne")

    monkeypatch.setattr(learn, "get_connection", boom)
    out = learn.observation("moise", seuils=SEUILS, now=NOW)
    assert out.get("ok") is False and "panne" in out.get("error", "")


# ------------------------------------------------------------------- grève

def candidate_row(**over):
    base = {
        "id": "c-1", "user_id": "moise", "metrique_a": "cpu_pct",
        "metrique_b": "ram_pct", "op": ">", "seuil_a": 5.0, "seuil_b": 50.0,
        "periodes": 1, "occurrences": 3, "occasions": 3, "taux": 1.0,
        "delai_moyen_s": 120, "fenetre_s": 900, "statut": "pending",
    }
    base.update(over)
    return base


def test_accept_ecrit_une_regle_apprise(monkeypatch):
    conn = SequenceConn([[candidate_row()], [{"id": "r-1"}]])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    appels = []
    monkeypatch.setattr("causality.engine.upsert_regle",
                        lambda **kw: appels.append(kw) or {"ok": True, "id": "r-1"})
    out = learn.decide_candidate("moise", "c-1", accept=True)
    assert out.get("ok") and out["data"]["statut"] == "accepted"
    (kw,) = appels
    assert kw["metrique"] == "cpu_pct" and kw["seuil"] == 5.0
    assert kw["action_kind"] == "predire"
    assert kw["confiance"] == learn.CONFIANCE_INITIALE == 0.30
    assert kw["delai_s"] == 120
    assert kw["verification"] == {"type": "metrique_sup", "metrique": "ram_pct",
                                  "seuil": 50.0}
    assert "ram_pct" in kw["prediction"] and "appris" in kw["prediction"]
    update_sql = conn.queries[-1][0]
    assert "statut = 'accepted'" in update_sql and "rule_id" in update_sql


def test_accept_echec_ecriture_candidate_restera_pending(monkeypatch):
    conn = SequenceConn([[candidate_row()]])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    monkeypatch.setattr("causality.engine.upsert_regle",
                        lambda **kw: {"ok": False, "error": "DB down"})
    out = learn.decide_candidate("moise", "c-1", accept=True)
    assert not out.get("ok") and out.get("candidate_id") == "c-1"
    assert all("statut = 'accepted'" not in q for q, _ in conn.queries)


def test_reject_archive_et_bloque_la_paire(monkeypatch):
    conn = SequenceConn([[candidate_row()]])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    out = learn.decide_candidate("moise", "c-1", accept=False)
    assert out.get("ok") and out["data"]["statut"] == "rejected"
    update_sql, _ = conn.queries[-1]
    assert "statut = 'rejected'" in update_sql
    # Le barrage à la re-proposition vient du check « toute ligne existante »
    # (test_observation_paire_deja_connue_ne_repropose_pas).


def test_decide_candidate_deja_tranched(monkeypatch):
    conn = SequenceConn([[candidate_row(statut="rejected")]])
    monkeypatch.setattr(learn, "get_connection", lambda: conn)
    out = learn.decide_candidate("moise", "c-1", accept=True)
    assert not out.get("ok") and "déjà tranchée" in out.get("error", "")


def test_list_candidates_statut_invalide():
    assert learn.list_candidates("moise", statut="n'importe quoi").get("ok") is False


# ------------------------------------------------------------------- hook

def test_hook_apprentissage_defensif():
    res = pengine._causalite_apprendre("moise", {"ram_pct": 90.0})
    assert res.get("ok") in (True, False)  # jamais d'exception propagée


def test_tick_branché_apprentissage(monkeypatch):
    """Le tick appelle le watcher avec les seuils du job fusionnés."""
    def fake_collect(user_id, capteur="machine", seuils=None, snapshot_fn=None):
        return {"ok": True, "capteur": capteur, "mesures": 1, "anomalies": [],
                "faits": []}

    monkeypatch.setattr(pengine, "get_connection", lambda: FakeConnStatic([{
        "id": "j-1", "user_id": "moise", "capteur": "machine", "intervalle_s": 10,
        "active": True, "seuils": {"cpu_pct": 50}, "dernier_run": None},
    ]))
    monkeypatch.setitem(pengine._CAPTEURS, "machine", fake_collect)
    monkeypatch.setattr(pengine, "_causalite_evaluer", lambda u, a: {"ok": True})
    appels = []
    monkeypatch.setattr(pengine, "_causalite_apprendre",
                        lambda u, s: appels.append((u, s)) or {"ok": True, "proposees": []})
    monkeypatch.setattr(pengine, "_marquer_run", lambda job_id: None)
    out = pengine.tick(now=NOW)
    assert out[0]["apprentissage"] == {"ok": True, "proposees": []}
    (user, seuils), = appels
    assert user == "moise"
    # seuils du job par-dessus les défauts de perception
    assert seuils["cpu_pct"] == 50 and seuils["ram_pct"] == 90.0


class FakeConnStatic:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, query, params=()):
        return FakeCursor(self.rows)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


# -------------------------------------------------- régression inter-phases

def test_regle_apprise_ouvre_a_030_et_passe_par_le_cycle_des_verdicts(monkeypatch):
    """Critère de fin : accept → règle à confiance 0.30 inscrite dans
    causal_rules ; le cycle des verdicts de Phase 4 (chemin SQL partagé)
    fait baisser cette confiance quand une prédiction est jugée fausse."""
    # 1) la règle apprise naît à 0.30 (colonne confiance écrite, pas le défaut)
    c = SequenceConn([[{"id": "r-1"}]])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.upsert_regle(
        "moise", "cpu_pct", 5.0, "predire", prediction="ram",
        delai_s=120, verification={"type": "metrique_sup"},
        confiance=learn.CONFIANCE_INITIALE,
    )
    assert out.get("ok")
    q, params = c.queries[0]
    assert "COALESCE(%s, 0.5)" in q and params[15] == 0.30
    # 2) sans confiance explicite (règle déclarée à la main), défaut 0.5
    c2 = SequenceConn([[{"id": "r-2"}]])
    monkeypatch.setattr(engine, "get_connection", lambda: c2)
    engine.upsert_regle("moise", "cpu_pct", 5.0, "evenement", evenement="x")
    assert c2.queries[0][1][15] is None
    # 3) le verdict FAUSSE fait baisser la confiance basse : 0.30 − 0.15
    assert engine.DELTA_VERDICT["fausse"] == -0.15
    assert learn.CONFIANCE_INITIALE + engine.DELTA_VERDICT["fausse"] == 0.15
