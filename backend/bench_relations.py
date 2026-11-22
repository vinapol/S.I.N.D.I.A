"""Benchmark A/B — Postgres (charge + infer_all) vs Neo4j (Cypher).

Scénario : une chaîne d'inclusion de N maillons + branches + instances au
bas de la chaîne. On mesure, sur le même contenu :

  1. écriture         store.add_* via l'abstraction (1 connexion PG par
                      écriture côté Postgres = le chemin réel de l'API ;
                      Bolt poolé côté Neo4j — à pondérer à la lecture)
  2. dérivé ∈         Postgres : get_full_graph + infer_all (fermeture Python)
                      Neo4j    : membres_derivees (Cypher, SUBSET*sauts)
  3. transitifs ≥ 3   Postgres : BFS Python sur la fermeture ⊆
                      Neo4j    : chemins_transitifs (Cypher)

Aucun LLM. Data de bench sous user_id « bench », purgée à la fin.
Usage : RELATIONS_BACKEND ignoré ; .venv/bin/python bench_relations.py [N]
"""

from __future__ import annotations

import os
import sys
import time


def _chrono(fn, *a, **k) -> tuple[float, object]:
    t0 = time.perf_counter()
    out = fn(*a, **k)
    return (time.perf_counter() - t0), out


def _progress(etape: str, duree: float) -> None:
    print(f"[bench] {etape}: {duree:.2f}s", flush=True)


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300

    os.environ.setdefault("RELATIONS_BACKEND", "postgres")
    from db import get_connection
    from core.infer import infer_all
    from core.relations_graph import get_full_graph
    from core.relations_store import add_instance, add_subset
    from graph import neo4j_store as neo

    maillons = [(f"n{i}", f"n{i + 1}") for i in range(n)] + [
        (f"n{i}", f"b{i}") for i in range(0, n, 10)  # branches courtes
    ]
    instances = [("e0", "n0"), ("e1", "n10"), ("e2", "n50")]
    user_pg, user_neo = "bench-pg", "bench-neo"

    # purge préalable : un run tué en cours ne doit pas polluer la mesure
    from graph.neo4j_store import nettoyer_user as _nettoyer_neo
    _nettoyer_neo(user_neo)
    conn = get_connection()
    try:
        for table in ("relation_subsets", "relation_instances"):
            conn.execute(
                f"DELETE FROM {table} WHERE user_id = %s", (user_pg,),
            )
        conn.commit()
    finally:
        conn.close()

    # ---------------------------------------------------------- écriture
    def ecrire_pg() -> float:
        t0 = time.perf_counter()
        for c, p in maillons:
            add_subset(user_pg, c, p)
        for e, s in instances:
            add_instance(user_pg, e, s)
        return time.perf_counter() - t0

    neo.nettoyer_user(user_neo)

    def ecrire_neo() -> float:
        t0 = time.perf_counter()
        for c, p in maillons:
            neo.add_subset(user_neo, c, p)
        for e, s in instances:
            neo.add_instance(user_neo, e, s)
        return time.perf_counter() - t0

    t_write_pg = ecrire_pg()
    _progress("écriture PG", t_write_pg)
    t_write_neo = ecrire_neo()
    _progress("écriture Neo4j", t_write_neo)

    # ------------------------------------------------------------ dérivé ∈
    t_pg_derive, g = _chrono(get_full_graph, user_pg)
    _progress("get_full_graph PG", t_pg_derive)
    t_pg_infer, deduit = _chrono(
        infer_all, g["subsets"], g["instances"],
    )
    _progress("infer_all PG", t_pg_infer)
    membres_pg = deduit["instances"]

    t_neo_derive, res_neo = _chrono(
        neo.membres_derivees, user_neo, max_hops=len(maillons) + 5,
    )
    _progress("membres_derivees Neo4j", t_neo_derive)
    assert res_neo["ok"], res_neo
    membres_neo = res_neo["data"]

    # coherence : même résultat minimal (instance directe + 1 chaîne fermée)
    e0_top = {("e0", f"n{i}") for i in range(n + 1)}
    assert e0_top <= membres_pg, "fermeture Postgres incomplète"
    assert e0_top <= membres_neo, "fermeture Neo4j incomplète"

    # ------------------------------------------------------- transitifs ≥ 3
    def transitifs_pg():
        """BFS sur le graphe BRUT (pas la fermeture) — comparable à Cypher."""
        subsets = g["subsets"]
        enfants: dict[str, set[str]] = {}
        for c, p in subsets:
            enfants.setdefault(c, set()).add(p)
        for e, s in instances:  # les instances sont des sauts de chemin aussi
            enfants.setdefault(e, set()).add(s)
        out = set()
        for source in {c for c, _ in subsets} | {e for e, _ in instances}:
            vus = {source}
            frontiere = [source]
            hops = 0
            while frontiere and hops < 30:
                suivante = []
                for noeud in frontiere:
                    for parent in enfants.get(noeud, ()):
                        if parent not in vus:
                            vus.add(parent)
                            suivante.append(parent)
                            if hops + 1 >= 3:
                                out.add((source, parent))
                frontiere = suivante
                hops += 1
        return out

    t_pg_trans, trans_pg = _chrono(transitifs_pg)
    _progress("BFS transitifs PG", t_pg_trans)
    t_neo_trans, res_trans = _chrono(
        neo.chemins_transitifs, user_neo, min_hops=3, max_hops=30, limit=100000,
    )
    _progress("chemins_transitifs Neo4j", t_neo_trans)
    assert res_trans["ok"], res_trans
    trans_neo = {(p["source"], p["cible"]) for p in res_trans["data"]}

    assert trans_pg == trans_neo, (
        f"désaccord A/B : {len(trans_pg)} vs {len(trans_neo)} paires ; "
        f"PG seul : {sorted(trans_pg - trans_neo)[:5]} ; "
        f"Neo4j seul : {sorted(trans_neo - trans_pg)[:5]}"
    )

    print(f"\n=== Benchmark A/B graphe — {len(maillons)} subset + {len(instances)} instances ===\n")
    print(f"{'op':<28}{'Postgres':>12}{'Neo4j':>12}")
    print(f"{'- ' * 26}")
    print(f"{'écriture (N opérations)':<28}{t_write_pg:>10.2f}s{t_write_neo:>10.2f}s")
    print(f"{'dériver ∈ (fermeture)':<28}{t_pg_derive + t_pg_infer:>10.2f}s{t_neo_derive:>10.2f}s")
    print(f"{'transitifs ≥ 3 hops':<28}{t_pg_trans:>10.2f}s{t_neo_trans:>10.2f}s")
    print(f"\n({len(membres_pg)} vs {len(membres_neo)} membres dérivés ; "
          f"{len(trans_pg)} vs {len(trans_neo)} chemins ≥ 3 hops)")

    # ------------------------------------------------------------- nettoyage
    conn = get_connection()
    try:
        for u in (user_pg, user_neo):
            for table in ("relation_subsets", "relation_instances"):
                conn.execute(
                    f"DELETE FROM {table} WHERE user_id = %s", (u,),
                )
        conn.commit()
    finally:
        conn.close()
    neo.nettoyer_user(user_neo)
    neo.close_driver()
    print("données de bench purgées")


if __name__ == "__main__":
    main()
