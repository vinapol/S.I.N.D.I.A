"""Tests négation / quantificateurs / arithmétique : moteur pur + guards + DB."""

from __future__ import annotations

import uuid

from core.infer import infer_all
from input.parse_guard import correct_intent
from tools.inference_tools import (
    assert_instance,
    assert_negative,
    compute_arith,
    deduce_membership,
    quant_query,
)


# ------------------------------------------------------------ moteur pur

def test_negation_blocks_rule_conclusion():
    derived = infer_all(
        subsets=set(),
        instances={("pingui", "oiseau"), ("toucan", "oiseau")},
        rules={("oiseau", "vole", "")},
        negatives={("not_instance", "pingui", "vole")},
    )
    assert ("pingui", "vole") not in derived["instances"]
    assert ("toucan", "vole") in derived["instances"]
    assert ("pingui", "vole") in derived["neg_instances"]


def test_negation_beats_direct_instance():
    derived = infer_all(
        subsets=set(),
        instances={("x", "a"), ("x", "a")},  # assertion contradictoire
        negatives={("not_instance", "x", "a")},
    )
    assert ("x", "a") not in derived["instances"]
    assert derived["neg_instances"] == {("x", "a")}


def test_negation_subset_closes():
    derived = infer_all(
        subsets={("oiseau", "animal"), ("canard", "oiseau")},
        instances=set(),
        negatives={("not_subset", "canard", "oiseau")},
    )
    assert ("canard", "oiseau") not in derived["subsets"]


def test_negation_returns_in_result():
    derived = infer_all(
        subsets=set(), instances=set(),
        negatives={("not_instance", "x", "a")},
    )
    assert derived["neg_instances"] == {("x", "a")}


# ------------------------------------------------------------ guichet guards

def _uid() -> str:
    return f"logic_{uuid.uuid4().hex[:8]}"


def test_guard_negation_verb():
    i, p = correct_intent("les pingouins ne volent pas", "ASSERT_SUBSET", {})
    assert i == "ASSERT_NEGATIVE", (i, p)
    assert p["kind"] == "not_instance"
    assert p["left_el"] == "pingouin"
    assert p["right_el"] == "vole"


def test_guard_negation_sont_pas_des():
    i, p = correct_intent(
        "les baleines ne sont pas des poissons", "ASSERT_SUBSET", {}
    )
    assert i == "ASSERT_NEGATIVE", (i, p)
    assert p["kind"] == "not_subset"
    assert p["left_el"] == "baleine"
    assert p["right_el"] == "poisson"


def test_guard_negation_est_pas_un():
    i, p = correct_intent(
        "un reptile n'est pas un mammifère", "ASSERT_INSTANCE", {}
    )
    assert i == "ASSERT_NEGATIVE", (i, p)
    assert p["kind"] == "not_instance"
    assert p["left_el"] == "reptile"
    assert p["right_el"] == "mammifere" or p["right_el"].startswith("mammif")


def test_guard_negation_pas_deduction_excuse():
    # sans négation : rien ne doit basculer en ASSERT_NEGATIVE
    # (copule au chat → mémoire Phase 2, conflit + candidates)
    i, _ = correct_intent("les chats sont des mammifères", "ASSERT_SUBSET", {})
    assert i == "REMEMBER"


def test_guard_count():
    i, p = correct_intent(
        "combien d'oiseaux sont dans mon graphe ?", "DEDUCE", {}
    )
    assert i == "QUANT_QUERY", (i, p)
    assert p["mode"] == "count"
    assert p["set_name"] == "oiseau"


def test_guard_exists():
    i, p = correct_intent(
        "y a-t-il des mammifères ?", "CHITCHAT", {}
    )
    assert i == "QUANT_QUERY", (i, p)
    assert p["mode"] == "exists"
    assert p["set_name"].startswith("mammif"), p


def test_guard_forall():
    i, p = correct_intent(
        "tous les oiseaux sont-ils des animaux ?", "CHITCHAT", {}
    )
    assert i == "QUANT_QUERY", (i, p)
    assert p["mode"] == "forall"
    assert p["set_name"] == "oiseau"
    assert p["superset"] == "animal"


def test_guard_arith():
    i, p = correct_intent("calcule (12 + 5) * 3", "CHITCHAT", {})
    assert i == "COMPUTE_ARITH", (i, p)
    assert p["expression"] == "(12+5)*3"

    i, p = correct_intent("combien font 2 fois 3 ?", "CHITCHAT", {})
    # « 2 fois 3 » n'est pas une expression pure → réservé au LLM
    assert i in {"COMPUTE_ARITH", "CHITCHAT"}, (i, p)

    i, p = correct_intent("42", "CHITCHAT", {})
    assert i == "COMPUTE_ARITH" and p["expression"] == "42", (i, p)


# ------------------------------------------------------------ arith tool

def test_arith_basics():
    assert compute_arith("(2+3)*7")["result"] == 35
    r = compute_arith("10/4")
    assert r["ok"] and abs(r["result"] - 2.5) < 1e-12
    assert compute_arith("2 ** 8")["result"] == 256
    assert compute_arith("-5 + 3")["result"] == -2
    assert compute_arith("7 % 3")["result"] == 1
    assert compute_arith("7 // 2")["result"] == 3
    assert compute_arith("2 ** 0.5")["ok"]  # racine carrée


def test_arith_float_entier():
    r = compute_arith("6/2")
    assert r["result"] == 3 and isinstance(r["result"], int)


def test_arith_div_zero():
    r = compute_arith("1/0")
    assert not r["ok"] and "zéro" in r["error"]


def test_arith_injection_refusee():
    for expr in (
        "__import__('os').system('ls')",
        "(1).__class__",
        "'a' * 5",
        "x + y",
        "1 if 2 else 3",
        "lambda: 2",
    ):
        r = compute_arith(expr)
        assert not r["ok"], expr


def test_arith_overflow():
    r = compute_arith("9 ** 9 ** 9")
    assert not r["ok"]
    r = compute_arith("10 ** 400")
    assert not r["ok"]


def test_arith_trop_long():
    assert not compute_arith("1+" * 120 + "1")["ok"]


# ------------------------------------------------------------ tools + DB

def test_assert_negative_db():
    uid = _uid()
    # règle : oiseau → vole ; négation : pingouin ne vole pas
    from tools.inference_tools import assert_rule
    assert_rule(uid, "oiseau", "vole", "")
    r = assert_negative(uid, "not_instance", "pingui", "vole")
    assert r["ok"] and r["kind"] == "not_instance", r
    assert_instance(uid, "pingui", "oiseau")
    assert_instance(uid, "toucan", "oiseau")

    d = deduce_membership(uid, "pingui", "vole")
    assert d["ok"] and d["belongs"] is False and d["negated"] is True, d
    d = deduce_membership(uid, "toucan", "vole")
    assert d["ok"] and d["belongs"] is True, d


def test_assert_negative_not_subset_db():
    uid = _uid()
    # baleine ⊆ poisson posé puis nié : contradiction, l'écriture est refusée
    # (décision PR #2) et le graphe dérivé garde ⊆ tel quel. Une négation sans
    # contradiction reste acceptée (voir test_assert_negative_*).
    from tools.inference_tools import assert_subset
    assert_subset(uid, "baleine", "poisson")
    r = assert_negative(uid, "not_subset", "baleine", "poisson")
    assert r["ok"] is False and r.get("refused")
    assert r["contradictions"][0]["kind"] == "subset_contradiction"
    r = assert_negative(uid, "not_subset", "baleine", "requin")
    assert r["ok"]

    from tools.inference_tools import derive_graph
    d = derive_graph(uid, cap=50, new_only=False)
    assert d["ok"]
    got = [tuple(x) for x in d.get("subsets") or []]
    assert ("baleine", "poisson") in got
    assert ("baleine", "requin") not in got


def test_quant_db():
    uid = _uid()
    assert_instance(uid, "toucan", "oiseau")
    assert_instance(uid, "pingui", "oiseau")
    from tools.inference_tools import assert_subset
    assert_subset(uid, "oiseau", "animal")

    c = quant_query(uid, "count", "oiseau")
    assert c["ok"] and c["count"] == 2, c

    e = quant_query(uid, "exists", "fleur")
    assert e["ok"] and e["exists"] is False, e

    f = quant_query(uid, "forall", "oiseau", "animal")
    assert f["ok"] and f["forall"] is True, f

    assert_instance(uid, "rocher", "mineral")
    f = quant_query(uid, "forall", "mineral", "animal")
    assert f["ok"] and f["forall"] is False and f["counterexamples"] == ["rocher"], f


def test_quant_mauvais_mode():
    r = quant_query(_uid(), "tous", "oiseau")
    assert not r["ok"]
    r = quant_query(_uid(), "forall", "oiseau")
    assert not r["ok"]  # superset manquant
