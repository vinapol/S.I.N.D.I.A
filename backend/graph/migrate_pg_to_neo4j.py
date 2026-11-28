"""Migration du graphe Postgres → Neo4j (Phase 5 bascule / Phase 9 décision).

Copie les 8 tables relation_* d'un user vers Neo4j via le store officiel
(``graph/neo4j_store``) — mêmes écritures que le reste du système
(norm_symbol inclus). Idempotent : MERGE partout, on peut rejouer.

Usage :
    PYTHONPATH=. python -m graph.migrate_pg_to_neo4j [--user moise] [--purge]

--purge vide le sous-graphe Neo4j du user avant l'import (repars à zéro).
"""

from __future__ import annotations

import argparse

from db import get_connection
from graph import neo4j_store
from graph.store import backend
from core.identity import DEFAULT_USER_ID


def lire_tables(conn, user_id: str) -> dict[str, list[dict]]:
    tables = {
        "subsets": "SELECT user_id, child, parent FROM relation_subsets WHERE user_id = %s",
        "instances": "SELECT user_id, element, set_name FROM relation_instances WHERE user_id = %s",
        "set_ops": "SELECT user_id, result, op, left_set, right_set FROM relation_set_ops WHERE user_id = %s",
        "decls": "SELECT user_id, name, domain, codomain FROM relation_decls WHERE user_id = %s",
        "pairs": "SELECT user_id, rel_name, left_el, right_el FROM relation_pairs WHERE user_id = %s",
        "rules": "SELECT user_id, condition, conclusion, exception FROM relation_rules WHERE user_id = %s",
        "negatives": "SELECT user_id, kind, left_el, right_el FROM relation_negatives WHERE user_id = %s",
        "triggers": "SELECT user_id, condition, tool_name FROM relation_tool_triggers WHERE user_id = %s",
    }
    out: dict[str, list[dict]] = {}
    for nom, sql in tables.items():
        out[nom] = [dict(r) for r in conn.execute(sql, (user_id,)).fetchall() or []]
    return out


def migrer(user_id: str, purge: bool = False) -> dict:
    if backend() != "neo4j":
        return {"ok": False,
                "error": "RELATIONS_BACKEND doit valoir neo4j pour migrer vers Neo4j"}
    conn = get_connection()
    try:
        tables = lire_tables(conn, user_id)
    finally:
        conn.close()

    if purge:
        neo4j_store.nettoyer_user(user_id)

    total_ecrites, erreurs = 0, []
    for row in tables["decls"]:
        res = neo4j_store.add_relation_decl(
            user_id, row["name"], row["domain"], row["codomain"])
        if not res.get("ok"):
            erreurs.append(("decls", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["subsets"]:
        res = neo4j_store.add_subset(user_id, row["child"], row["parent"])
        if not res.get("ok"):
            erreurs.append(("subsets", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["instances"]:
        res = neo4j_store.add_instance(user_id, row["element"], row["set_name"])
        if not res.get("ok"):
            erreurs.append(("instances", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["pairs"]:
        res = neo4j_store.add_pair(
            user_id, row["rel_name"], row["left_el"], row["right_el"])
        if not res.get("ok"):
            erreurs.append(("pairs", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["set_ops"]:
        res = neo4j_store.add_set_op(
            user_id, row["result"], row["op"], row["left_set"], row["right_set"])
        if not res.get("ok"):
            erreurs.append(("set_ops", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["rules"]:
        res = neo4j_store.add_rule(
            user_id, row["condition"], row["conclusion"], row["exception"] or "")
        if not res.get("ok"):
            erreurs.append(("rules", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["negatives"]:
        res = neo4j_store.add_negative(
            user_id, row["kind"], row["left_el"], row["right_el"])
        if not res.get("ok"):
            erreurs.append(("negatives", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))
    for row in tables["triggers"]:
        res = neo4j_store.add_tool_trigger(
            user_id, row["condition"], row["tool_name"])
        if not res.get("ok"):
            erreurs.append(("triggers", row, res.get("error")))
        total_ecrites += int(res.get("ok", False))

    return {
        "ok": not erreurs,
        "user_id": user_id,
        "lues": {k: len(v) for k, v in tables.items()},
        "ecrites": total_ecrites,
        "erreurs": erreurs[:20],
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--user", default=DEFAULT_USER_ID)
    args.add_argument("--purge", action="store_true")
    parsed = args.parse_args()
    print(migrer(parsed.user, parsed.purge))
