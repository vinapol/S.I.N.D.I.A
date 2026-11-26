"""Charge le graphe complet pour infer_all()."""

from __future__ import annotations

from db import get_connection
from graph.store import vers_neo4j


def get_full_graph(user_id: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import get_full_graph as _neo
        return _neo(user_id)

    conn = get_connection()
    try:
        subsets = conn.execute(
            "SELECT child, parent FROM relation_subsets WHERE user_id=%s",
            (user_id,),
        ).fetchall()
        instances = conn.execute(
            """
            SELECT element, set_name, coalesce(poids, 1.0) AS poids
            FROM relation_instances WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        ops = conn.execute(
            """
            SELECT result, op, left_set, right_set
            FROM relation_set_ops WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        decls = conn.execute(
            "SELECT name, domain, codomain FROM relation_decls WHERE user_id=%s",
            (user_id,),
        ).fetchall()
        pairs = conn.execute(
            """
            SELECT rel_name, left_el, right_el
            FROM relation_pairs WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        rules = conn.execute(
            """
            SELECT condition, conclusion, exception
            FROM relation_rules WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        negatives = conn.execute(
            """
            SELECT kind, left_el, right_el
            FROM relation_negatives WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        return {
            "subsets": {(r["child"], r["parent"]) for r in subsets},
            "instances": {(r["element"], r["set_name"]) for r in instances},
            "instances_weighted": [
                {
                    "element": r["element"],
                    "set_name": r["set_name"],
                    "poids": float(r["poids"] or 1.0),
                }
                for r in instances
            ],
            "set_ops": {
                (r["result"], r["op"], r["left_set"], r["right_set"])
                for r in ops
            },
            "decls": {
                (r["name"], r["domain"], r["codomain"]) for r in decls
            },
            "pairs": {
                (r["rel_name"], r["left_el"], r["right_el"]) for r in pairs
            },
            "rules": {
                (r["condition"], r["conclusion"], r["exception"])
                for r in rules
            },
            "negatives": {
                (r["kind"], r["left_el"], r["right_el"]) for r in negatives
            },
        }
    finally:
        conn.close()
