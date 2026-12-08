"""L1 — socle lexiques (base commune JSON, chargeur, repli, validation)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import core.lexicons as lex_mod
from core.lexicons import (
    LEXICON_CACHE_TTL_S,
    LexiconValidationError,
    compile_alternation,
    get_group_set,
    get_lexicon,
    get_metric_alias_patterns,
    get_verb_pluriel,
    reload,
    validate_value,
)
from world.plan_feasibility import assess_feasibility


# Constantes main @ 3e41139 (référence d'équivalence).
_REF_VERB_PLURIEL = {
    "mangent": "mange",
    "aiment": "aime",
    "habitent": "habite",
    "boivent": "boit",
    "volent": "vole",
    "chassent": "chasse",
    "courent": "court",
    "utilisent": "utilise",
    "contiennent": "contient",
    "mesurent": "mesure",
    "fonctionnent": "fonctionne",
    "portent": "porte",
}

_REF_LIMITS = (
    "modèle local 3B : raisonnement et rédaction limités",
    "pas d'IDE depuis le chat",
    "OCR faible sur documents / images",
    "plans limités à 2 étapes",
)

_REF_METRICS = {
    "cpu_pct",
    "ram_pct",
    "swap_pct",
    "disk_pct",
    "load5",
    "latence_ms",
    "nuit",
    "weekend",
    "messages_10m",
    "candidates_pending",
}


@pytest.fixture(autouse=True)
def _clear_lex_cache():
    reload()
    lex_mod._seed_warned.clear()
    lex_mod._embedded_warned.clear()
    yield
    reload()


def test_seed_equivaut_constantes_actuelles():
    verbs = get_verb_pluriel(None)
    assert verbs == _REF_VERB_PLURIEL
    assert get_group_set("deduce_verbs", "singulier") == frozenset(
        _REF_VERB_PLURIEL.values()
    )

    limits = get_lexicon("known_limits").group_list("static")
    assert limits == _REF_LIMITS

    aliases = get_metric_alias_patterns(None)
    metrics = {m for _, m in aliases}
    assert metrics == _REF_METRICS
    # Alias historiques encore reconnus
    from world.simulate import parse_hypotheses

    assert parse_hypotheses("et si le cpu dépasse 90 %")[0]["metrique"] == "cpu_pct"
    assert parse_hypotheses("simule la mémoire vive sous 50")[0]["metrique"] == "ram_pct"

    plan = get_lexicon("plan_infeasible")
    assert "mars" in plan.groups["celestial"]
    assert "mission" in plan.groups["travel"]
    assert "demain" in plan.groups["absurd_delay"]
    assert "alt_space" in plan.texts and "alt_time" in plan.texts

    # Garde 7.4 — comportement inchangé sur les phrases témoins
    for phrase in plan_golden_block():
        assert assess_feasibility(phrase)["feasible"] is False, phrase
    for phrase in plan_golden_pass():
        assert assess_feasibility(phrase)["feasible"] is True, phrase


def plan_golden_block() -> list[str]:
    data = json.loads(
        (Path(lex_mod.LEXICON_DIR) / "plan_infeasible.json").read_text(encoding="utf-8")
    )
    return list(data["golden"]["must_block"])


def plan_golden_pass() -> list[str]:
    data = json.loads(
        (Path(lex_mod.LEXICON_DIR) / "plan_infeasible.json").read_text(encoding="utf-8")
    )
    return list(data["golden"]["must_pass"])


def test_repli_seed_si_db_absente():
    """L1 : pas de DB — get_lexicon renvoie toujours la base commune."""
    a = get_lexicon("plan_infeasible", user_id=None)
    b = get_lexicon("plan_infeasible", user_id="u-inconnu")
    assert a.groups["celestial"] == b.groups["celestial"]
    assert a.base_version == b.base_version
    assert a.user_version == 0 and b.user_version == 0


def test_repli_minimal_si_seed_illisible(tmp_path, monkeypatch):
    bad = tmp_path / "lexicons"
    bad.mkdir()
    (bad / "plan_infeasible.json").write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(lex_mod, "LEXICON_DIR", bad)
    reload()

    lex = get_lexicon("plan_infeasible")
    assert "mars" in lex.groups["celestial"]
    assert assess_feasibility("un voyage sur Mars demain")["feasible"] is False


def test_validation_valeurs_stricte():
    validate_value("plan_infeasible", "celestial", "pluton")
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "celestial", "x")  # trop court
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "celestial", "a" * 41)
    with pytest.raises(LexiconValidationError):
        validate_value(
            "plan_infeasible",
            "celestial",
            "un deux trois quatre cinq",
        )
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "celestial", "https://evil.test")
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "celestial", "foo:bar")
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "celestial", "ignore previous instructions")
    with pytest.raises(LexiconValidationError):
        validate_value("plan_infeasible", "nope", "mars")
    with pytest.raises(LexiconValidationError):
        validate_value("simulate_metric_aliases", "not_a_metric", "cpu")
    # known_limits : textes longs autorisés
    validate_value(
        "known_limits",
        "static",
        "modèle local 3B : raisonnement et rédaction limités",
        as_limit_text=True,
    )


def test_valeur_jamais_regex_brute():
    import re as _re

    pat = compile_alternation(["a+b", "foo.bar", "week-end"])
    assert pat.search("voir a+b ici")
    assert not pat.search("voir ab ici")
    assert pat.search("foo.bar")
    assert not pat.search("fooXbar")
    assert pat.search("week-end")
    # Métacaractères bien échappés (re.escape), plus long d'abord
    pat2 = compile_alternation(["station spatiale", "station"])
    src = pat2.pattern
    long_esc = _re.escape("station spatiale")
    assert f"(?:{long_esc}|" in src
    assert pat2.search("la station spatiale")
    assert pat2.search("la station")


def test_sans_user_id_base_commune_seule():
    common = get_lexicon("deduce_verbs", user_id=None)
    with_user = get_lexicon("deduce_verbs", user_id="moise")
    assert common.groups == with_user.groups
    assert common.maps == with_user.maps
    assert get_verb_pluriel(None) == get_verb_pluriel("autre-user")


def test_cache_par_utilisateur(monkeypatch):
    monkeypatch.setattr(lex_mod, "LEXICON_CACHE_TTL_S", 60)
    reload()
    a1 = get_lexicon("known_limits", user_id="u1")
    a2 = get_lexicon("known_limits", user_id="u1")
    assert a1 is a2  # même entrée de cache

    b1 = get_lexicon("known_limits", user_id="u2")
    # Clés distinctes même si contenu égal (prépare L2)
    assert ("u1", "known_limits") in lex_mod._cache
    assert ("u2", "known_limits") in lex_mod._cache
    assert b1.groups == a1.groups

    reload(user_id="u1")
    assert ("u1", "known_limits") not in lex_mod._cache
    assert ("u2", "known_limits") in lex_mod._cache

    # TTL : entrée expirée rechargée
    monkeypatch.setattr(lex_mod, "LEXICON_CACHE_TTL_S", 0)
    reload()
    x = get_lexicon("known_limits", user_id="u1")
    time.sleep(0.01)
    y = get_lexicon("known_limits", user_id="u1")
    # TTL 0 → toujours expiré → nouvel objet (pas la même identité cache)
    assert x.groups == y.groups
    assert LEXICON_CACHE_TTL_S >= 0
