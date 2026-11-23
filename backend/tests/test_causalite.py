"""Phase 4 — causalité : règles agenda, prédictions, file d'actions.

Sans DB réelle ni LLM : FakeConn de séquence, horloge figée.
"""

from datetime import datetime, timedelta

import pytest

import causality.engine as engine
import perception.engine as pengine
from causality.clock import HorlogeFigee

NOW = datetime(2026, 11, 22, 10, 0, 0)

REGE_RAM = {
    "id": "11111111-1111-1111-1111-111111111111",
    "declencheur": "anomalie",
    "metrique": "ram_pct",
    "op": ">",
    "seuil": 90.0,
    "periodes": 1,
    "action_kind": "evenement",
    "evenement": "alarme : RAM saturée",
    "tool_name": None,
    "args_json": {},
    "prediction": None,
    "delai_s": None,
    "verification": {},
    "anti_spam_s": 300,
    "confiance": 0.5,
    "dernier_declenchement": None,
}


class SequenceConn:
    """FakeConn : chaque exécution consomme la liste de lignes suivante."""

    def __init__(self, reponses=None):
        self.reponses = list(reponses or [])
        self.queries: list[tuple[str, tuple]] = []
        self.commit_count = 0
        self.closed = False

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        rows = self.reponses.pop(0) if self.reponses else []
        return FakeCursor(rows)

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """FakeConn statique : mêmes lignes pour toutes les requêtes."""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.queries: list[tuple[str, tuple]] = []

    def execute(self, query, params=()):
        self.queries.append((query, tuple(params)))
        return FakeCursor(self.rows)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def conn(monkeypatch):
    c = SequenceConn([[]])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    return c


@pytest.fixture
def brancher_get_connection(monkeypatch):
    """Invite : brancher une séquence de FakeConn sur engine.get_connection."""
    def brancher(*conns):
        file = iter(conns)
        monkeypatch.setattr(engine, "get_connection", lambda: next(file))
        return conns
    return brancher


def regle(**over):
    base = dict(REGE_RAM)
    base.update(over)
    return base


# ---------------------------------------------------------------- horloge

def test_horloge_figee_avance():
    h = HorlogeFigee(NOW)
    assert h.maintenant() == NOW
    assert h.avance(minutes=5) == NOW + timedelta(minutes=5)


# ------------------------------------------------------------- déclencheur

def test_declenchee_anomalie_simple():
    r = regle()
    assert engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 95}], [{"anomalie": True}])


def test_declenchee_pas_d_anomalie_courante():
    r = regle()
    assert not engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 50}], [{"anomalie": True}])


def test_declenchee_periodes_2_exige_2_mesures_en_anomalie():
    r = regle(periodes=2)
    assert engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 95}],
                             [{"anomalie": True}, {"anomalie": True}])
    assert not engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 95}],
                                 [{"anomalie": True}, {"anomalie": False}])
    assert not engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 95}], [{"anomalie": True}])


def test_declenchee_op_inf():
    r = regle(op="<", seuil=5.0)
    assert engine.declenchee(r, [{"metrique": "ram_pct", "valeur": 3}], [{"anomalie": True}])


def test_declenchee_declencheur_inconnu():
    assert not engine.declenchee(regle(declencheur="autre"), [], [])


# -------------------------------------------------------------- upsert

def test_upsert_regle_valide_ecrit(monkeypatch):
    c = SequenceConn([[{"id": "abc-1"}]])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.upsert_regle(
        "moise", "ram_pct", 90.0, "evenement", evenement="alarme",
    )
    assert out["ok"] and out["id"] == "abc-1"
    q, params = c.queries[0]
    assert "INSERT INTO causal_rules" in q
    assert "ram_pct" in params


def test_upsert_regle_rejets_multi():
    cas = [
        ({"metrique": "", "seuil": 90}, "métrique requise"),
        ({"metrique": "ram_pct", "seuil": 90}, "op inconnu"),
        ({"metrique": "ram_pct", "seuil": 90, "action_kind": "autre"}, "action_kind"),
        ({"metrique": "ram_pct", "seuil": 90, "evenement": ""}, "contenu requis"),
        ({"metrique": "ram_pct", "seuil": 90, "prediction": "x", "delai_s": 0}, "delai_s"),
    ]
    op_options = [None, "≈", None, None, None]
    kinds = ["evenement", "evenement", None, "evenement", "predire"]
    for (kwargs, fragment), op, kind in zip(cas, op_options, kinds):
        c = SequenceConn([[]])
        orig = engine.get_connection
        try:
            engine.get_connection = lambda: c
            full = {"action_kind": kind or "evenement", "evenement": "alarme"}
            if op is not None:
                full["op"] = op
            full.update(kwargs)
            out = engine.upsert_regle("moise", **full)
            assert out["ok"] is False, kwargs
            assert fragment in out["error"]
        finally:
            engine.get_connection = orig
    assert not c.queries  # les cas d'erreur n'écrivent rien


def test_upsert_regle_tool_inconnu():
    c = SequenceConn([[]])
    orig = engine.get_connection
    try:
        engine.get_connection = lambda: c
        out = engine.upsert_regle(
            "moise", "ram_pct", 90, "tool", tool_name="pas_un_tool", args_json={},
        )
        assert out["ok"] is False and "inconnu" in out["error"]
    finally:
        engine.get_connection = orig


def test_upsert_regle_predire_sans_delai_rejete():
    c = SequenceConn([[]])
    orig = engine.get_connection
    try:
        engine.get_connection = lambda: c
        out = engine.upsert_regle(
            "moise", "ram_pct", 90, "predire", prediction="ram redescend", delai_s=0,
        )
        assert out["ok"] is False
    finally:
        engine.get_connection = orig


# ------------------------------------------------------- évaluer : événement

def test_evaluer_declenche_evenement(monkeypatch):
    evenements = []

    def fake_create_event(**kw):
        evenements.append(kw)
        return {"ok": True, "data": {"id": "e-1"}}

    import memory.events as mem_events
    monkeypatch.setattr(mem_events, "create_event", fake_create_event)
    c = SequenceConn([
        [regle()],                              # SELECT causal_rules
        [{"anomalie": True}],                   # SELECT dernières mesures
        [],                                     # SELECT dedup events (aucun récent)
        None,                                   # UPDATE causal_rules (retour ignoré)
        [],                                     # SELECT predictions
    ])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    assert out["ok"] and len(out["declenchements"]) == 1
    d = out["declenchements"][0]
    assert d["action"] == "evenement" and d["ok"]
    assert evenements[0]["contenu"] == "alarme : RAM saturée"
    assert evenements[0]["source"] == "inference:regle"
    assert evenements[0]["rule_id"] == regle()["id"]
    # écrit via la connexion partagée de evaluer (transaction unique)
    assert evenements[0]["conn"] is c


def test_evaluer_evenement_deduplique(monkeypatch):
    """Le même événement dans la fenêtre anti_spam_s n'est pas réécrit."""
    import memory.events as mem_events
    monkeypatch.setattr(
        mem_events, "create_event",
        lambda **kw: pytest.fail("événement identique déjà journalisé"),
    )
    c = SequenceConn([
        [regle()],                # SELECT causal_rules
        [{"anomalie": True}],     # SELECT dernières mesures
        [{"id": "e-1"}],          # SELECT events (identique récent → déjà là)
        None,                     # UPDATE causal_rules
        [],                       # SELECT predictions
    ])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    d = out["declenchements"][0]
    assert d["action"] == "evenement" and d["ok"] and d["deduplique"]


def test_evaluer_laisse_tranche_si_pas_d_anomalie(monkeypatch):
    import memory.events as mem_events
    monkeypatch.setattr(mem_events, "create_event",
                        lambda **kw: pytest.fail("ne doit pas être appelé"))
    c = SequenceConn([
        [regle()],                              # SELECT causal_rules
        [{"anomalie": False}],                  # dernières mesures
        [],                                     # SELECT predictions
    ])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 50}],
                         clock=HorlogeFigee(NOW))
    assert out["ok"] and out["declenchements"] == []


# ------------------------------------------------------------ évaluer : tool

def test_evaluer_tool_auto_safe_execute_sans_file(monkeypatch):
    appels = []
    import tools.registry as registry

    monkeypatch.setitem(registry.TOOL_FUNCS, "list_files",
                        lambda user_id, **kw: appels.append((user_id, kw)) or {"ok": True})
    r = regle(action_kind="tool", tool_name="list_files", evenement=None)
    c = SequenceConn([[r], [{"anomalie": True}], None, []])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    assert appels == [("moise", {})]
    assert out["declenchements"][0]["en_attente"] is False
    assert not any("INSERT INTO action_queue" in q for q, _ in c.queries)


def test_evaluer_tool_sortant_va_en_file(monkeypatch):
    appels = []
    import tools.registry as registry

    monkeypatch.setitem(registry.TOOL_FUNCS, "mail_send",
                        lambda user_id, **kw: appels.append((user_id, kw)) or {"ok": True})
    r = regle(action_kind="tool", tool_name="mail_send",
              args_json={"to": "a@b.c", "subject": "RAM"}, evenement=None)
    c = SequenceConn([[r], [{"anomalie": True}], [], None, []])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    assert appels == []  # jamais exécuté sans confirmation
    inserts = [q for q, _ in c.queries if "INSERT INTO action_queue" in q]
    assert len(inserts) == 1
    assert out["declenchements"][0]["en_attente"] is True


def test_evaluer_tool_approuve_s_execute_directement(monkeypatch):
    appels = []
    import tools.registry as registry

    monkeypatch.setitem(registry.TOOL_FUNCS, "mail_send",
                        lambda user_id, **kw: appels.append((user_id, kw)) or {"ok": True})
    r = regle(action_kind="tool", tool_name="mail_send",
              args_json={"to": "a@b.c", "subject": "RAM"}, evenement=None)
    c = SequenceConn([[r], [{"anomalie": True}], [{"approuve": True}], None, []])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    assert len(appels) == 1
    assert out["declenchements"][0]["en_attente"] is False


# ---------------------------------------------------------------- anti-spam

def test_evaluer_laisse_tranche_antispam(monkeypatch):
    r = regle(dernier_declenchement=NOW - timedelta(seconds=120))
    c = SequenceConn([[r], [{"anomalie": True}], []])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    assert out["declenchements"] == []


# ---------------------------------------------------------- évaluer : predire

def test_evaluer_action_predire_insere_prediction(monkeypatch):
    r = regle(action_kind="predire", evenement=None,
              prediction="la RAM redescend sous 90",
              delai_s=600, verification={"type": "metrique_inf",
                                         "metrique": "ram_pct", "seuil": 90})
    c = SequenceConn([[r], [{"anomalie": True}], None, [], []])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine.evaluer("moise", [{"metrique": "ram_pct", "valeur": 95}],
                         clock=HorlogeFigee(NOW))
    d = out["declenchements"][0]
    assert d["action"] == "predire"
    assert d["echeance"] == (NOW + timedelta(seconds=600)).isoformat()
    insert = next((p for q, p in c.queries if "INSERT INTO predictions" in q))
    assert insert[2] == "la RAM redescend sous 90"


# -------------------------------------------------------- verdicts prédiction

def test_verifier_contenu_metrique_inf():
    c = FakeConn([{"valeur": 84.0}])
    assert engine.verifier_contenu(
        c, "moise", {"type": "metrique_inf", "metrique": "ram_pct", "seuil": 90},
    ) == "correcte"
    c = FakeConn([{"valeur": 94.0}])
    assert engine.verifier_contenu(
        c, "moise", {"type": "metrique_inf", "metrique": "ram_pct", "seuil": 90},
    ) == "fausse"
    c = FakeConn([])
    assert engine.verifier_contenu(
        c, "moise", {"type": "metrique_inf", "metrique": "ram_pct", "seuil": 90},
    ) == "indeterminee"


def test_verifier_contenu_format_inconnu_indetermine():
    assert engine.verifier_contenu(FakeConn([{"valeur": 10}]), "moise", {"type": "x"}) \
        == "indeterminee"


def test_prediction_fausse_baisse_confiance_borne(monkeypatch):
    """Le critère fin : prédiction fausse → confiance règle −0,15 (borné)."""
    c = SequenceConn([                       # _verifier_predictions direct :
        [{"id": "p-1", "rule_id": "r-1", "contenu": "ram redescend",
          "verification": {"type": "metrique_inf", "metrique": "ram_pct", "seuil": 90}}],
        [{"valeur": 94.0}],                  # dernière mesure : toujours > 90 → fausse
        None,                                # UPDATE predictions
        [{"confiance": 0.35}],               # UPDATE causal_rules (0.5 − 0.15)
    ])
    monkeypatch.setattr(engine, "get_connection", lambda: c)
    out = engine._verifier_predictions(c, "moise", HorlogeFigee(NOW), NOW)
    assert len(out) == 1
    v = out[0]
    assert v["verdict"] == "fausse" and v["delta_confiance"] == -0.15
    update_regle = next(q for q, _ in c.queries
                        if "confiance = GREATEST" in q)
    assert update_regle
    update_pred = next(q for q, _ in c.queries if "UPDATE predictions" in q)
    assert "verdict = %s" in update_pred


def test_prediction_correcte_monte_confiance():
    c = SequenceConn([                       # _verifier_predictions direct :
        [{"id": "p-2", "rule_id": "r-1", "contenu": "ram redescend",
          "verification": {"type": "metrique_inf", "metrique": "ram_pct", "seuil": 90}}],
        [{"valeur": 71.0}],
        None,
        [{"confiance": 0.55}],
    ])
    out = engine._verifier_predictions(c, "moise", HorlogeFigee(NOW), NOW)
    assert out[0]["verdict"] == "correcte" and out[0]["delta_confiance"] == 0.05


# ----------------------------------------------------------- file d'actions

def test_decider_action_approuve_execute(monkeypatch):
    appels = []
    import tools.registry as registry

    monkeypatch.setitem(registry.TOOL_FUNCS, "mail_send",
                        lambda user_id, **kw: appels.append((user_id, kw)) or {"ok": True})
    read_conn = SequenceConn([[
        {"id": "act-1", "tool_name": "mail_send",
         "args": {"to": "a@b.c", "subject": "RAM"}},
    ]])
    write_conn = SequenceConn([None])
    conns = iter([read_conn, write_conn])
    monkeypatch.setattr(engine, "get_connection", lambda: next(conns))
    out = engine.decider_action("moise", "act-1", approuve=True)
    assert out["statut"] == "executed"
    assert appels == [("moise", {"to": "a@b.c", "subject": "RAM"})]
    update = write_conn.queries[0][0]
    assert "statut = %s" in update


def test_decider_action_rejete_n_execute_pas(monkeypatch):
    import tools.registry as registry

    monkeypatch.setitem(registry.TOOL_FUNCS, "mail_send",
                        lambda user_id, **kw: pytest.fail("ne doit pas être appelé"))
    read_conn = SequenceConn([[
        {"id": "act-2", "tool_name": "mail_send", "args": {}},
    ]])
    write_conn = SequenceConn([None])
    conns = iter([read_conn, write_conn])
    monkeypatch.setattr(engine, "get_connection", lambda: next(conns))
    out = engine.decider_action("moise", "act-2", approuve=False)
    assert out["statut"] == "rejected"


def test_decider_action_inexistante_erreur():
    c = SequenceConn([[]])
    orig = engine.get_connection
    try:
        engine.get_connection = lambda: c
        out = engine.decider_action("moise", "zero", approuve=True)
        assert out["ok"] is False
    finally:
        engine.get_connection = orig


# ------------------------------------------------------------- hook tick

def test_tick_branche_causalite(monkeypatch):
    """Le tick de perception évalue l'agenda causal après la collecte."""
    def fake_collect(user_id, capteur="machine", seuils=None, snapshot_fn=None):
        return {"ok": True, "capteur": capteur, "mesures": 1,
                "anomalies": [{"metrique": "ram_pct", "valeur": 95,
                               "seuil": 90, "unite": "%"}], "faits": []}

    monkeypatch.setattr(pengine, "get_connection", lambda: FakeConn([{
        "id": "j-1", "user_id": "moise", "capteur": "machine", "intervalle_s": 10,
        "active": True, "seuils": {}, "dernier_run": None},
    ]))
    monkeypatch.setitem(pengine._CAPTEURS, "machine", fake_collect)
    appels = []
    monkeypatch.setattr(pengine, "_causalite_evaluer",
                        lambda u, a: appels.append((u, a)) or {"ok": True})
    monkeypatch.setattr(pengine, "_causalite_apprendre",
                        lambda u, s: {"ok": True, "proposees": []})
    monkeypatch.setattr(pengine, "_marquer_run", lambda job_id: None)
    out = pengine.tick(now=NOW)
    assert len(out) == 1
    assert appels == [("moise", [{"metrique": "ram_pct", "valeur": 95,
                                  "seuil": 90, "unite": "%"}])]
    assert out[0]["causalite"] == {"ok": True}


def test_hook_causal_defensif():
    """Le hook causal est défensif : une panne ne bloque pas la perception."""
    res = pengine._causalite_evaluer("moise", [])
    assert res.get("ok") in (True, False)  # jamais d'exception propagée


# ------------------------------------------------------- extension assert_rule

def test_assert_rule_causale_route_vers_causalite(monkeypatch):
    """assert_rule avec métrique + seuil + action → causality.upsert_regle."""
    import tools.inference_tools as it

    appels = []
    monkeypatch.setattr("causality.engine.upsert_regle",
                        lambda **kw: appels.append(kw) or {"ok": True})
    out = it.assert_rule(
        "moise", "anomalie", "evenement", metrique="ram_pct", seuil="90",
        predire="la RAM redescend", delai_min=10,
    )
    assert out["ok"]
    kw = appels[0]
    assert kw["metrique"] == "ram_pct" and kw["seuil"] == 90.0
    assert kw["action_kind"] == "predire"
    assert kw["delai_s"] == 600
    assert kw["verification"]["type"] == "metrique_inf"


def test_assert_rule_legacy_tombe_dans_add_rule(monkeypatch):
    import tools.inference_tools as it

    appels = []
    monkeypatch.setattr("tools.inference_tools.add_rule",
                        lambda *a, **k: appels.append((a, k)) or {"ok": True})
    out = it.assert_rule("moise", "oiseau", "ailes")
    assert out["ok"]
    assert appels[0][0][:3] == ("moise", "oiseau", "ailes")
