"""L3 — candidates HITL : irréaliste, contestation, verbe, métrique, quotas."""

from __future__ import annotations

import pytest

import core.lexicon_entries as entries
import core.lexicon_hitl as hitl
from core.lexicons import reload
from world.plan_feasibility import assess_feasibility


U1 = "lex-hitl-u1"


@pytest.fixture(autouse=True)
def _mem_backend():
    entries.set_backend("memory")
    entries.clear_memory()
    hitl.reset_hitl_state_for_tests()
    reload()
    yield
    hitl.reset_hitl_state_for_tests()
    entries.clear_memory()
    reload()
    entries.set_backend("auto")


def test_refus_irrealiste_cree_candidate_hitl():
    out = hitl.on_plan_rejected_unrealistic(
        U1,
        plan_id="plan-1",
        goal="Planifie un voyage sur Pluton demain",
        reason="irréaliste",
    )
    assert out["ok"] is True
    assert out["n"] >= 1
    created = out["created"]
    assert any(c.get("source") == "hitl" for c in created)
    assert any(c.get("statut") == "pending" for c in created)
    entry = created[0]
    assert entry["trigger"]["kind"] == "hitl_decision"
    assert entry["trigger"].get("plan_id") == "plan-1"
    # Pas encore actif
    assert assess_feasibility("Planifie un voyage sur Pluton", U1)["feasible"] is True


def test_refus_sans_irrealiste_ne_cree_pas():
    out = hitl.on_plan_rejected_unrealistic(
        U1,
        plan_id="plan-2",
        goal="Réunion client à Lyon",
        reason="pas le bon moment",
    )
    assert out.get("skipped") is True


def test_contestation_faisable_cree_remove():
    hitl.remember_infeasible(
        U1,
        "un voyage sur Mars demain",
        reason="destination céleste",
        matched=[{"grp": "celestial", "value": "mars"}],
    )
    out = hitl.on_feasibility_contest(U1, "si, c'est faisable")
    assert out["ok"] is True
    entry = out["created"][0]
    assert entry["op"] == "remove"
    assert entry["value"].casefold() == "mars"
    assert entry["source"] == "hitl"
    assert entry["statut"] == "pending"
    assert entry["trigger"]["kind"] == "hitl_decision"


def test_unrouted_verbe_avec_regle():
    hitl.set_rule_conclusions_for_tests(U1, {"nage"})
    out = hitl.on_unrouted_verb_question(U1, "Est-ce que Pingu nage ?")
    assert out["ok"] is True
    entry = out["entry"]
    assert entry["lexicon"] == "deduce_verbs"
    assert entry["grp"] == "singulier"
    assert entry["value"] == "nage"
    assert entry["source"] == "hitl"
    assert entry["statut"] == "pending"


def test_unrouted_verbe_sans_regle_ignore():
    hitl.set_rule_conclusions_for_tests(U1, {"vole"})
    out = hitl.on_unrouted_verb_question(U1, "Est-ce que Pingu nage ?")
    assert out.get("skipped") is True


def test_metrique_non_reconnue_trois_fois():
    for i in range(2):
        r = hitl.on_metric_unrecognized(U1, "et si la mémoire dépasse 90")
        assert r["ok"] is True
        assert r["count"] == i + 1
        assert r.get("pending_candidate") is False

    r3 = hitl.on_metric_unrecognized(U1, "et si la mémoire dépasse 90")
    assert r3["ok"] is True
    assert r3["count"] == 3
    assert r3.get("pending_candidate") is True
    entry = r3["entry"]
    assert entry["lexicon"] == "simulate_metric_aliases"
    assert entry["grp"] == "ram_pct"
    assert entry["source"] == "hitl"
    assert entry["statut"] == "pending"


def test_quota_auto_jour_hitl():
    # 5 candidates hitl OK
    for i in range(5):
        r = entries.create_candidate(
            U1,
            lexicon="plan_infeasible",
            grp="celestial",
            value=f"astre{i}x",
            source="hitl",
            trigger={"kind": "hitl_decision", "message": f"t{i}"},
        )
        assert r["ok"] is True, r

    over = entries.create_candidate(
        U1,
        lexicon="plan_infeasible",
        grp="celestial",
        value="astre99x",
        source="hitl",
        trigger={"kind": "hitl_decision", "message": "over"},
    )
    assert over["ok"] is False
    assert over["error"] == "quota_auto_jour"


def test_expire_pending_auto_jamais_user():
    # Remplir avec user_chat (n'expirent pas) + autos
    for i in range(18):
        r = entries.create_candidate(
            U1,
            lexicon="plan_infeasible",
            grp="celestial",
            value=f"userplan{i}",
            source="user_chat",
            trigger={"kind": "user_message"},
        )
        assert r["ok"], r

    # 3 hitl → total 21 pending, expire les hitl les plus anciennes
    for i in range(3):
        r = entries.create_candidate(
            U1,
            lexicon="plan_infeasible",
            grp="space",
            value=f"orbitehitl{i}",
            source="hitl",
            trigger={"kind": "hitl_decision", "message": f"h{i}"},
        )
        # peut réussir en expirant d'anciennes autos ; à la 3e on dépasse
        assert r["ok"] or r.get("error") in ("quota_pending", "quota_auto_jour"), r

    pending = entries.list_entries(U1, lexicon="plan_infeasible", statut="pending", limit=500)
    user_pending = [p for p in pending if p["source"] == "user_chat"]
    assert len(user_pending) == 18
    assert all(p["statut"] == "pending" for p in user_pending)

    audits = entries.list_audit(U1, limit=50)
    expire_actions = [a for a in audits if a.get("action") == "expire_quota"]
    # Si expire a tourné, l'audit le note
    assert len(pending) <= entries.PENDING_QUOTA or expire_actions
