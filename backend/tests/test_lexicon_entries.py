"""L2 — candidates lexiques, témoins, isolation, undo/rollback."""

from __future__ import annotations

import pytest

import core.lexicon_entries as entries
import core.lexicons as lex_mod
from core.lexicons import get_lexicon, reload
from core.dispatch import dispatch
from input.parse_guard import fast_path
from world.plan_feasibility import assess_feasibility


U1 = "lex-u1"
U2 = "lex-u2"


@pytest.fixture(autouse=True)
def _mem_backend():
    entries.set_backend("memory")
    entries.clear_memory()
    reload()
    yield
    entries.clear_memory()
    reload()
    entries.set_backend("auto")


def test_commande_utilisateur_cree_candidate_pas_active():
    hit = fast_path("Ajoute Pluton aux destinations impossibles")
    assert hit is not None
    assert hit[0] == "LEXICON_EDIT"
    payload = {**hit[1], "user_id": U1}
    out = dispatch(hit[0], payload, "Ajoute Pluton aux destinations impossibles")
    assert out["ok"] is True
    entry = out["lexicon_entry"]
    assert entry["statut"] == "pending"
    assert entry["value"].casefold() == "pluton"
    # Garde inchangée avant validation
    assert assess_feasibility("Planifie un voyage sur Pluton", U1)["feasible"] is True
    lex = get_lexicon("plan_infeasible", U1)
    assert "pluton" not in {v.casefold() for v in lex.groups["celestial"]}


def test_valide_candidate_active_apres_temoins():
    created = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message", "message": "ajoute pluton"},
    )
    assert created["ok"]
    sid = created["entry"]["short_id"]
    decided = entries.decide(U1, str(sid), accept=True)
    assert decided["ok"] is True
    assert decided["entry"]["statut"] == "active"
    assert assess_feasibility("Planifie un voyage sur Pluton", U1)["feasible"] is False
    assert assess_feasibility("Planifie un voyage sur Pluton", U2)["feasible"] is True


def test_temoins_refusent_activation_trop_large():
    created = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="mission",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    assert created["ok"]
    sid = created["entry"]["short_id"]
    decided = entries.decide(U1, str(sid), accept=True)
    assert decided["ok"] is False
    assert decided["error"] == "witness_refuse"
    entry = entries.get_entry(U1, str(sid))
    assert entry["statut"] == "pending"
    assert "mission" in (decided.get("reply") or "").casefold() or decided.get(
        "witness_report"
    )


def test_rejette_candidate():
    created = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    out = entries.decide(U1, created["entry"]["id"], accept=False)
    assert out["ok"]
    assert out["entry"]["statut"] == "rejected"


def test_decision_autre_utilisateur_refusee():
    created = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    sid = created["entry"]["short_id"]
    assert entries.get_entry(U2, str(sid)) is None
    out = entries.decide(U2, str(sid), accept=True)
    assert out["ok"] is False
    assert out["error"] == "introuvable"
    # Chat
    hit = fast_path(f"valide la candidate {sid}")
    assert hit and hit[0] == "LEXICON_DECIDE"
    reply = dispatch(
        hit[0],
        {**hit[1], "user_id": U2},
        f"valide la candidate {sid}",
    )
    assert reply["ok"] is False


def test_short_id_par_utilisateur():
    a = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    b = entries.create_candidate(
        U2,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    assert a["entry"]["short_id"] == 1
    assert b["entry"]["short_id"] == 1


def test_dedoublonnage_normalise():
    a = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="Pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    b = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    assert b.get("duplicate") is True
    assert b["entry"]["short_id"] == a["entry"]["short_id"]
    # Déjà dans la base commune
    common = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="mars",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    assert common["ok"] is False
    assert common["error"] == "deja_present"


def test_quota_pending():
    for i in range(20):
        r = entries.create_candidate(
            U1,
            lexicon="plan_infeasible",
            grp="celestial",
            value=f"astro{i:02d}",
            source="user_chat",
            trigger={"kind": "user_message"},
        )
        assert r["ok"], r
    over = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="astro99",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    assert over["ok"] is False
    assert over["error"] == "quota_pending"


def test_annule_dernier_ajout_et_rollback_version():
    c1 = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    entries.decide(U1, c1["entry"]["id"], accept=True)
    c2 = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="ceres",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    entries.decide(U1, c2["entry"]["id"], accept=True)
    assert assess_feasibility("voyage sur ceres demain", U1)["feasible"] is False

    undo = entries.undo_last(U1)
    assert undo["ok"]
    # ceres retiré, pluton encore actif
    lex = get_lexicon("plan_infeasible", U1)
    vals = {v.casefold() for v in lex.groups["celestial"]}
    assert "ceres" not in vals
    assert "pluton" in vals

    # Nouvelle activation puis rollback à 0
    c3 = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="space",
        value="orbite basse",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    # "orbite basse" may fail validation (length/words) — use "cosmos"
    if not c3.get("ok"):
        c3 = entries.create_candidate(
            U1,
            lexicon="plan_infeasible",
            grp="space",
            value="cosmos",
            source="user_chat",
            trigger={"kind": "user_message"},
        )
    assert c3["ok"], c3
    entries.decide(U1, c3["entry"]["id"], accept=True)
    rb = entries.rollback(U1, "plan_infeasible", to_version=0)
    assert rb["ok"]
    lex2 = get_lexicon("plan_infeasible", U1)
    # plus d'ajouts actifs (tout > 0 retired)
    assert "pluton" not in {v.casefold() for v in lex2.groups["celestial"]}


def test_audit_ecrit():
    c = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    entries.decide(U1, c["entry"]["id"], accept=True)
    audit = entries.list_audit(U1, limit=20)
    actions = {a["action"] for a in audit}
    assert "create" in actions
    assert "accept" in actions


def test_isolation_deux_utilisateurs():
    c = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    entries.decide(U1, c["entry"]["id"], accept=True)
    assert "pluton" in {
        v.casefold() for v in get_lexicon("plan_infeasible", U1).groups["celestial"]
    }
    assert "pluton" not in {
        v.casefold() for v in get_lexicon("plan_infeasible", U2).groups["celestial"]
    }
    assert assess_feasibility("Planifie un voyage sur Pluton", U1)["feasible"] is False
    assert assess_feasibility("Planifie un voyage sur Pluton", U2)["feasible"] is True


def test_declencheur_externe_refuse():
    bad = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "web_page", "url": "https://evil.test"},
    )
    assert bad["ok"] is False
    assert bad["error"] == "trigger_kind_refuse"

    bad2 = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message", "source": "web", "tags": ["web"]},
    )
    assert bad2["ok"] is False
    assert bad2["error"] == "trigger_externe_refuse"


def test_cache_par_utilisateur_apres_ecriture():
    get_lexicon("plan_infeasible", U1)
    get_lexicon("plan_infeasible", U2)
    assert ("U1", "plan_infeasible") not in lex_mod._cache  # case
    assert (U1, "plan_infeasible") in lex_mod._cache
    assert (U2, "plan_infeasible") in lex_mod._cache
    c = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="pluton",
        source="user_chat",
        trigger={"kind": "user_message"},
    )
    entries.decide(U1, c["entry"]["id"], accept=True)
    # Invalidation U1 seulement
    assert (U1, "plan_infeasible") not in lex_mod._cache
    assert (U2, "plan_infeasible") in lex_mod._cache
