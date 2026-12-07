"""Tests règles si/alors : moteur pur + tool avec Postgres."""

from __future__ import annotations

import uuid

from core.infer import infer_all
from core.infer_rules import apply_rules
from tools.inference_tools import assert_instance, assert_rule, deduce_membership


# ------------------------------------------------------------ moteur pur

def test_rules_fire_on_members():
    derived = infer_all(
        subsets=set(),
        instances={("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
    )
    assert ("toucan", "vole") in derived["instances"]


def test_rules_exception_blocks():
    derived = infer_all(
        subsets=set(),
        instances={("pingui", "oiseau"), ("pingui", "pingouin"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "pingouin")},
    )
    assert ("pingui", "vole") not in derived["instances"]
    assert ("toucan", "vole") in derived["instances"]


def test_rules_chain_to_fixpoint():
    derived = infer_all(
        subsets=set(),
        instances={("x", "a")},
        rules={("a", "b", ""), ("b", "c", "")},
    )
    assert ("x", "b") in derived["instances"]
    assert ("x", "c") in derived["instances"]


def test_rules_feed_subset_propagation():
    # règle vers un ensemble ⊆ B : propagation ∈ continue par inclusion
    derived = infer_all(
        subsets={("vole", "animal")},
        instances={("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
    )
    assert ("toucan", "animal") in derived["instances"]


def test_apply_rules_cap_no_loop():
    rules = {("a", "b", ""), ("b", "a", "")}  # cycle possible
    out = apply_rules({("x", "a")}, rules)
    assert ("x", "a") in out and ("x", "b") in out


# ------------------------------------------------------------ tools + DB

def _uid() -> str:
    return f"rules_{uuid.uuid4().hex[:8]}"


def test_guard_tous_sauf_sont():
    from input.parse_guard import correct_intent

    i, p = correct_intent(
        "tous les oiseaux sont des voyageurs sauf les pingouins", "ASSERT_SUBSET", {}
    )
    assert i == "ASSERT_RULE", (i, p)
    assert p["condition"] == "oiseau"
    assert p["conclusion"] == "voyageur"
    assert p["exception"] == "pingouin"


def test_guard_tous_verbe_ent():
    from input.parse_guard import correct_intent

    i, p = correct_intent(
        "tous les oiseaux volent sauf les pingouins", "ASSERT_SUBSET", {}
    )
    assert i == "ASSERT_RULE", (i, p)
    assert p["condition"] == "oiseau"
    assert p["conclusion"] == "vole"
    assert p["exception"] == "pingouin"

    i, p = correct_intent("tous les oiseaux volent", "CHITCHAT", {})
    assert i == "ASSERT_RULE" and p["condition"] == "oiseau", (i, p)

    # inclusion classique sans exception : copule au chat → mémoire Phase 2
    i, _ = correct_intent("tous les chats sont des mammifères", "ASSERT_SUBSET", {})
    assert i == "REMEMBER"


def test_assert_rule_and_deduce_via_rules():
    uid = _uid()
    r = assert_rule(uid, "oiseau", "vole", "pingouin")
    assert r["ok"] and r["condition"] == "oiseau", r

    assert_instance(uid, "toucan", "oiseau")
    d = deduce_membership(uid, "toucan", "vole")
    assert d["ok"] and d["belongs"] is True and d["via_rules"] is True, d

    assert_instance(uid, "pingui", "oiseau")
    assert_instance(uid, "pingui", "pingouin")
    d = deduce_membership(uid, "pingui", "vole")
    assert d["ok"] and d["belongs"] is False, d

    # en base le fait de base n'est pas « via_rules »
    d = deduce_membership(uid, "toucan", "oiseau")
    assert d["belongs"] is True and d["via_rules"] is False


def test_deduce_reports_exception_block(monkeypatch):
    """Pingu bloqué par exception ; Titi via_rules — sans DB."""
    graph = {
        "subsets": set(),
        "instances": {
            ("pingu", "oiseau"),
            ("pingu", "pingouin"),
            ("titi", "oiseau"),
        },
        "set_ops": set(),
        "decls": set(),
        "pairs": set(),
        "rules": {("oiseau", "vole", "pingouin")},
        "negatives": set(),
    }
    monkeypatch.setattr(
        "tools.inference_tools.get_graph", lambda _uid: graph
    )
    monkeypatch.setattr(
        "causality.graph_causal.explain_membership",
        lambda *a, **k: {"ok": True, "steps": [{"kind": "rule", "detail": "règle oiseau→vole"}]},
    )

    d_p = deduce_membership("u", "pingu", "vole")
    assert d_p["ok"] and d_p["belongs"] is False
    assert d_p.get("blocked_by_exception")
    assert ("oiseau", "vole", "pingouin") in d_p["blocked_by_exception"]

    d_t = deduce_membership("u", "titi", "vole")
    assert d_t["ok"] and d_t["belongs"] is True and d_t["via_rules"] is True
    assert not d_t.get("blocked_by_exception")
