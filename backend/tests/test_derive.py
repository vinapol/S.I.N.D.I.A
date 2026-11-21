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
