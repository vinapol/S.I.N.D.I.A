"""Branchement automatique du moteur (derive_graph) — sans LLM ni base."""

from tools import inference_tools as it

GRAPH_CHAIN = {
    "subsets": {("chat", "mammifère"), ("mammifère", "animal")},
    "instances": {("felix", "chat")},
    "set_ops": set(),
    "decls": set(),
    "pairs": set(),
}


def _tuples(rows):
    return [tuple(r) for r in rows]


def test_new_only_excludes_stored_assertions(monkeypatch):
    monkeypatch.setattr(it, "get_graph", lambda uid: GRAPH_CHAIN)
    d = it.derive_graph("moise", new_only=True)
    assert d["ok"]
    new = _tuples(d["new_instances"])
    # Félix ∈ chat est stocké → absent des "nouvelles" déductions
    assert ("felix", "chat") not in new
    # Mais la chaîne déduite y est
    assert ("felix", "mammifère") in new
    assert ("felix", "animal") in new
    assert ("felix", "mammifère") not in _tuples(d["new_subsets"])


def test_full_mode_returns_whole_derived_graph(monkeypatch):
    monkeypatch.setattr(it, "get_graph", lambda uid: GRAPH_CHAIN)
    d = it.derive_graph("moise", new_only=False)
    assert d["ok"]
    assert ("felix", "chat") in _tuples(d["instances"])
    assert ("felix", "animal") in _tuples(d["instances"])
    assert ("chat", "animal") in _tuples(d["subsets"])
    assert d["counts"]["instances"] == 3


def test_new_only_subset_chain(monkeypatch):
    monkeypatch.setattr(it, "get_graph", lambda uid: GRAPH_CHAIN)
    d = it.derive_graph("moise", new_only=True)
    # seule la combinaison chat ⊆ animal est dérivable et non stockée
    assert ("chat", "animal") in _tuples(d["new_subsets"])
    assert ("chat", "mammifère") not in _tuples(d["new_subsets"])
    assert ("mammifère", "animal") not in _tuples(d["new_subsets"])


def test_ops_and_error_paths(monkeypatch):
    g = {
        "subsets": set(),
        "instances": {("felix", "chat"), ("rex", "chien")},
        "set_ops": {("animaux", "union", "chat", "chien")},
        "decls": set(),
        "pairs": set(),
    }
    monkeypatch.setattr(it, "get_graph", lambda uid: g)
    d = it.derive_graph("moise", new_only=True)
    assert ("felix", "animaux") in _tuples(d["new_instances"])
    assert ("rex", "animaux") in _tuples(d["new_instances"])

    def boom(uid):
        raise RuntimeError("graphe cassé")

    monkeypatch.setattr(it, "get_graph", boom)
    d = it.derive_graph("moise")
    assert not d["ok"]


def test_deduce_membership_inclusion(monkeypatch):
    """« les X sont des Y ? » quand X est un ensemble : la clôture subset répond."""
    g = {
        "subsets": {("gribouis", "felin"), ("felin", "mammifere")},
        "instances": set(),
        "set_ops": set(),
        "decls": set(),
        "pairs": set(),
    }
    monkeypatch.setattr(it, "get_graph", lambda uid: g)
    d = it.deduce_membership("moise", "gribouis", "Mammifère")
    assert d["ok"] and d["belongs"] is True
    # pas entaillé : gribouï ⊆ félin ne donne pas gribouï ⊆ chien
    d2 = it.deduce_membership("moise", "gribouis", "chien")
    assert d2["belongs"] is False


def test_deduce_membership_negation_subset(monkeypatch):
    g = {
        "subsets": {("a", "b")},
        "instances": set(),
        "set_ops": set(),
        "decls": set(),
        "pairs": set(),
        "negatives": {("not_subset", "a", "c")},
    }
    monkeypatch.setattr(it, "get_graph", lambda uid: g)
    d = it.deduce_membership("moise", "a", "c")
    assert d["ok"] and d["belongs"] is False and d["negated"] is True


def test_norm_sans_accent_ni_majuscule():
    """é/è/ê → e, casse oubliée : « équidé » == « equide » == « Equidé »."""
    from core.relations_store import norm_symbol

    assert norm_symbol("Équidés") == norm_symbol("equide") == norm_symbol("équidé")
    assert norm_symbol("Herissons") == norm_symbol("hérissons")
    import input.parse_guard as pg

    assert pg.singularize("Équidés") == "Equide"  # casse préservée pour l'affiche
