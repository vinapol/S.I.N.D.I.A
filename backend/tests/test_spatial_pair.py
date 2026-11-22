"""Localisation spatiale : « lyon est en france » → pair situé_dans.

Trois chemins, une seule extraction (spatial_pair du parse_guard) :
assertion → REMEMBER + candidate pair (file À valider) ;
question → DEDUCE_PAIR (déduction graphe, jamais le prior du LLM).
"""

from input.narrate import narrate
from input.parse_guard import correct_intent, fast_path
import memory.relations_candidates as rc


def _nulls(**keep):
    base = {
        k: None
        for k in ("content", "query", "child", "parent", "element", "set_name")
    }
    base.update(keep)
    return base


# ---------------------------------------------------------------- extraction

def test_extract_pair_spatiale_est_en():
    assert rc.extract_candidates("lyon est en france") == [
        {"kind": "pair", "gauche": "lyon", "rel": "situé_dans", "droite": "france"}
    ]


def test_extract_pair_spatiale_variantes():
    for texte in (
        "lyon se trouve en france",
        "lyon est situé en france",
        "lyon est situé dans la france",
        "les penguins sont dans le zoo",
        "le libre est sur la table",
        "paris se trouve au centre du val de loire",
    ):
        cands = rc.extract_candidates(texte)
        assert len(cands) == 1, texte
        assert cands[0]["kind"] == "pair", texte
        assert cands[0]["rel"] == "situé_dans", texte


def test_extract_permalie_negation_et_question():
    assert rc.extract_candidates("lyon n'est pas en france") == []
    assert rc.extract_candidates("les penguins ne sont pas dans le zoo") == []
    assert rc.extract_candidates("lyon est en france ?") == []
    assert rc.extract_candidates("où se trouve le canari ?") == []


def test_extract_copules_inchangent():
    assert rc.extract_candidates("les veladriens sont des cétacides") == [
        {"kind": "subset", "gauche": "veladrien", "rel": "", "droite": "cetacide"}
    ]
    assert rc.extract_candidates("lyon est une ville") == [
        {"kind": "instance", "gauche": "lyon", "rel": "", "droite": "ville"}
    ]


# ------------------------------------------------------------------ fast_path

def test_fast_path_assertion_spatiale_remember():
    i, p = fast_path("lyon est en france")
    assert i == "REMEMBER"
    assert p == _nulls(content="lyon est en france")
    # parité avec le garde post-LLM (pire cas : LLM en CHITCHAT/ASSERT_*)
    for intent in ("CHITCHAT", "ASSERT_INSTANCE", "ASSERT_SUBSET"):
        i2, p2 = correct_intent("lyon est en france", intent, {})
        assert i2 == "REMEMBER", (intent, i2, p2)


def test_fast_path_question_spatiale_deduce_pair():
    i, p = fast_path("lyon est en france ?")
    assert i == "DEDUCE_PAIR"
    assert p["rel_name"] == "situé_dans"
    assert p["left_el"] == "lyon"
    assert p["right_el"] == "france"

    i, p = fast_path("est-ce que lyon est en france ?")
    assert i == "DEDUCE_PAIR"
    assert p["left_el"] == "lyon" and p["right_el"] == "france"


def test_fast_path_parite_question_spatiale():
    # pire cas : le LLM renvoyait DEDUCE avec set_name « en france » (garbage)
    i2, p2 = correct_intent(
        "lyon est en france ?",
        "DEDUCE",
        {"element": "lyon", "set_name": "en france"},
    )
    assert i2 == "DEDUCE_PAIR"
    assert p2["left_el"] == "lyon" and p2["right_el"] == "france"


def test_fast_path_questions_non_spatiales_inserves():
    assert fast_path("où est-ce que j'habite ?") is not None  # RECALL ancré
    assert fast_path("où se trouve le canari ?") is None  # LLM décide
    # les questions de copules restent DEDUCE (pas DEDUCE_PAIR)
    i, _ = fast_path("est-ce que les dauphins sont des poissons ?")
    assert i == "DEDUCE"


def test_fast_path_question_interrogative_pas_un_sujet():
    # « qui est dans la cuisine ? » : « qui » n'est pas un élément du graphe
    assert fast_path("qui est dans la cuisine ?") is None


# ------------------------------------------------------------------ narration

def test_narrate_deduce_pair_templates():
    oui = narrate(
        "",
        task="deduce_pair",
        result={
            "ok": True, "rel_name": "situe_dan", "left_el": "lyon",
            "right_el": "france", "belongs": True, "negated": False,
            "pairs": [],
        },
    )
    assert oui.startswith("Oui") and "lyon" in oui and "france" in oui

    non = narrate(
        "",
        task="deduce_pair",
        result={
            "ok": True, "rel_name": "situe_dan", "left_el": "lyon",
            "right_el": "allemagne", "belongs": False, "negated": True,
            "pairs": [],
        },
    )
    assert non.startswith("Non") and "allemagne" in non

    indet = narrate(
        "",
        task="deduce_pair",
        result={
            "ok": True, "rel_name": "situe_dan", "left_el": "lyon",
            "right_el": "mars", "belongs": False, "negated": False,
            "pairs": [],
        },
    )
    assert "Je ne peux pas déduire" in indet
