"""Phase 5 — backend Neo4j : parité avec l'abstraction Postgres.

Skippés si Neo4j n'est pas joignable (tests contre la stack docker).
"""

import pytest

import core.relations_ops as ops
import core.relations_store as store
import memory.relations_manage as manage
from graph.neo4j_store import (
    chaines_causales,
    chemins_transitifs,
    close_driver,
    get_driver,
    get_full_graph,
    membres_derivees,
    nettoyer_user,
)


def _neo4j_up() -> bool:
    try:
        get_driver()
        return True
    except Exception:
        return False


NEO4J_OK = _neo4j_up()

pytestmark = pytest.mark.skipif(not NEO4J_OK, reason="Neo4j non joignable")


@pytest.fixture
def user_id(monkeypatch):
    """Active le backend Neo4j pour le grain de persistance + user dédié."""
    monkeypatch.setenv("RELATIONS_BACKEND", "neo4j")
    yield "test-neo4j"


@pytest.fixture(autouse=True)
def nettoie():
    yield
    try:
        nettoyer_user("test-neo4j")
    finally:
        close_driver()


def test_parite_ecriture_lecture(user_id):
    assert store.add_subset(user_id, "dauphins", "mammiferes")["ok"]
    assert store.add_instance(user_id, "flipper", "dauphins")["ok"]
    assert ops.add_pair(user_id, "mange", "dauphin", "poisson")["ok"]
    assert ops.add_set_op(user_id, "marins", "union", "dauphins", "plongeurs")["ok"]
    assert ops.add_relation_decl(user_id, "mange", "animal", "nourriture")["ok"]
    assert store.add_rule(user_id, "mammifere", "vivant")["ok"]
    assert store.add_negative(user_id, "not_instance", "poisson", "mammiferes")["ok"]

    g = get_full_graph(user_id)
    assert g["subsets"] == {("dauphin", "mammifere")}
    assert g["instances"] == {("flipper", "dauphin")}
    assert g["pairs"] == {("mange", "dauphin", "poisson")}
    assert g["set_ops"] == {("marin", "union", "dauphin", "plongeur")}
    assert g["decls"] == {("mange", "animal", "nourriture")}
    assert g["rules"] == {("mammifere", "vivant", "")}
    assert g["negatives"] == {("not_instance", "poisson", "mammifere")}


def test_parite_list_relations(user_id):
    store.add_subset(user_id, "chiens", "canides")
    out = manage.list_relations(user_id)
    assert out["ok"]
    assert out["data"]["subsets"] == [{"child": "chien", "parent": "canide"}]


def test_parite_deletes(user_id):
    store.add_subset(user_id, "chevaux", "equides")
    assert manage.delete_subset(user_id, "chevaux", "equides")["ok"]
    assert manage.delete_subset(user_id, "chevaux", "equides")["ok"] is False
    assert get_full_graph(user_id)["subsets"] == set()


def test_idempotence_merges(user_id):
    for _ in range(3):
        store.add_subset(user_id, "a", "b")
    assert get_full_graph(user_id)["subsets"] == {("a", "b")}


def test_chemins_transitifs_3_hops(user_id):
    for child, parent in [
        ("plankton", "zooplancton"),
        ("zooplancton", "crustace"),
        ("crustace", "arthropode"),
        ("arthropode", "animal"),
    ]:
        assert store.add_subset(user_id, child, parent)["ok"]
    out = chemins_transitifs(user_id, min_hops=3)
    assert out["ok"]
    chemins = {tuple(p["chemin"]) for p in out["data"]}
    assert ("plankton", "zooplancton", "crustace", "arthropode") in chemins
    assert all(len(p["chemin"]) >= 4 for p in out["data"])


def test_chaines_causales(user_id):
    for cond, concl in [
        ("anomalie_ram", "evenement_ram"),
        ("evenement_ram", "alerte_moisissure"),
    ]:
        assert store.add_rule(user_id, cond, concl)["ok"]
    out = chaines_causales(user_id)
    assert out["ok"]
    chaines = {(p["source"], p["cible"], p["profondeur"]) for p in out["data"]}
    assert ("anomalie_ram", "alerte_moisissure", 2) in chaines
    assert ("anomalie_ram", "evenement_ram", 1) in chaines


def test_fermeture_cypher_vs_infer_python(user_id):
    """La fermeture ∈ via Cypher retombe sur les pieds du moteur Python."""
    from core.infer import infer_all

    store.add_subset(user_id, "mammifere", "animal")
    store.add_subset(user_id, "dauphin", "mammifere")
    store.add_instance(user_id, "flipper", "dauphin")
    g = get_full_graph(user_id)
    via_cypher = membres_derivees(user_id)["data"]
    via_python = infer_all(g["subsets"], g["instances"])["instances"]
    assert via_cypher == via_python


# --- renommage de symbole (UI Phase 6, branche Neo4j) ---

def test_rename_symbol_maj_le_graphe(user_id):
    from graph.store import vers_neo4j

    assert vers_neo4j()
    store.add_subset(user_id, "equidea", "mammifere")
    store.add_instance(user_id, "zebre", "equidea")
    ops.add_pair(user_id, "hennit", "zebre", "equidea")
    ops.add_set_op(user_id, "equidea_plus", "union", "equidea", "bovides")
    ops.add_relation_decl(user_id, "hennit", "equidea", "son")
    store.add_rule(user_id, "equidea_blesse", "veterinaire")

    res = manage.rename_symbol(user_id, "equidea", "equidae")
    assert res["ok"] is True
    ch = res["data"]["changements"]
    assert ch["relation_subsets.child"] == 1
    assert ch["relation_instances.set_name"] == 1
    assert ch["relation_set_ops.left_set"] == 1
    assert ch["relation_decls.domain"] == 1
    assert ch["relation_pairs.right_el"] == 1
    # rien à renommer côté parent de subset ni rel_name de paire ici
    assert "relation_subsets.parent" not in ch
    assert "relation_pairs.rel_name" not in ch

    g = get_full_graph(user_id)
    assert ("equidae", "mammifere") in g["subsets"]
    assert ("zebre", "equidae") in g["instances"]
    assert ("hennit", "zebre", "equidae") in g["pairs"]
    assert ("equidea_plus", "union", "equidae", "bovide") in g["set_ops"]
    assert ("hennit", "equidae", "son") in g["decls"]
    # arête REGLE : suit le nœud renommé
    assert ("equidea_blesse", "veterinaire", "") in g["rules"]


def test_rename_collision_annule_tout(user_id):
    store.add_subset(user_id, "chien", "canide")
    store.add_subset(user_id, "chat", "felide")
    res = manage.rename_symbol(user_id, "chien", "chat")
    assert res["ok"] is False
    assert "collision" in res["error"]
    g = get_full_graph(user_id)
    assert ("chien", "canide") in g["subsets"]
    assert ("chat", "felide") in g["subsets"]


def test_rename_pair_collision_annule_tout(user_id):
    ops.add_pair(user_id, "mange", "chien", "croquette")
    ops.add_pair(user_id, "boit", "chien", "croquette")
    res = manage.rename_symbol(user_id, "mange", "boit")
    assert res["ok"] is False
    assert "collision" in res["error"]
    g = get_full_graph(user_id)
    assert ("mange", "chien", "croquette") in g["pairs"]
    assert ("boit", "chien", "croquette") in g["pairs"]


def test_rename_identique_et_absent(user_id):
    assert "identique" in manage.rename_symbol(user_id, "chien", "CHIEN")["error"]
    assert "absent" in manage.rename_symbol(user_id, "inconnu", "autre")["error"]
