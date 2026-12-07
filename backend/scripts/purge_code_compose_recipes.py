"""Purge Neo4j des synchros ``code_compose_recipes`` (glue / hypothesis LLM).

Les recettes étaient remontées via ``compose_graph.sync_recipes_to_graph`` /
``learn_recipe`` → ``bump_compose`` avec ``source=learn:compose`` et
éventuellement ``recipe_id``. Labels / relations (cf. ``graph/neo4j_store``) :

  (:ComposeUnion {user_id, a, b})-[:IMPLIES {poids, recipe_id?, source}]->(:Symbole)
  (:Symbole)-[:COMPOSE_IN]->(:ComposeUnion)

Ce script **ne s'exécute jamais automatiquement**. Dry-run par défaut ;
``--apply`` obligatoire pour supprimer.

Usage (depuis ``sindia/backend``) ::

  PYTHONPATH=. python -m scripts.purge_code_compose_recipes
  PYTHONPATH=. python -m scripts.purge_code_compose_recipes --user moise
  PYTHONPATH=. python -m scripts.purge_code_compose_recipes --user moise --apply
"""

from __future__ import annotations

import argparse
import json
from typing import Any


# Labels / rels découverts dans compose_graph → neo4j_store.bump_compose
COMPOSE_UNION_LABEL = "ComposeUnion"
SYMBOL_LABEL = "Symbole"
IMPLIES_REL = "IMPLIES"
COMPOSE_IN_REL = "COMPOSE_IN"
LEARN_SOURCE = "learn:compose"


def preview_compose_recipe_sync(user_id: str | None = None) -> dict[str, Any]:
    """Compte les ``IMPLIES`` issus des recettes (recipe_id ou source learn:compose)."""
    from graph import neo4j_store as neo

    try:
        if user_id:
            rows = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL} {{user_id: $u}})-[r:{IMPLIES_REL}]->(c:{SYMBOL_LABEL})
                WHERE r.recipe_id IS NOT NULL OR coalesce(r.source, '') = $src
                RETURN un.user_id AS user_id, un.a AS left_el, un.b AS right_el,
                       c.nom AS result, r.recipe_id AS recipe_id, r.source AS source,
                       coalesce(r.poids, 1.0) AS poids
                LIMIT 5000
                """,
                u=user_id,
                src=LEARN_SOURCE,
            )
        else:
            rows = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL})-[r:{IMPLIES_REL}]->(c:{SYMBOL_LABEL})
                WHERE r.recipe_id IS NOT NULL OR coalesce(r.source, '') = $src
                RETURN un.user_id AS user_id, un.a AS left_el, un.b AS right_el,
                       c.nom AS result, r.recipe_id AS recipe_id, r.source AS source,
                       coalesce(r.poids, 1.0) AS poids
                LIMIT 5000
                """,
                src=LEARN_SOURCE,
            )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "count": 0, "samples": []}

    samples = [
        {
            "user_id": r.get("user_id"),
            "left_el": r.get("left_el"),
            "right_el": r.get("right_el"),
            "result": r.get("result"),
            "recipe_id": r.get("recipe_id"),
            "source": r.get("source"),
            "poids": r.get("poids"),
        }
        for r in (rows or [])[:12]
    ]
    return {
        "ok": True,
        "count": len(rows or []),
        "samples": samples,
        "labels": {
            "nodes": [COMPOSE_UNION_LABEL, SYMBOL_LABEL],
            "relationships": [IMPLIES_REL, COMPOSE_IN_REL],
        },
        "match": {"source": LEARN_SOURCE, "recipe_id_not_null": True},
    }


def purge_compose_recipe_sync(
    user_id: str | None = None,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Supprime les arêtes ``IMPLIES`` (et unions orphelines) issues des recettes."""
    prev = preview_compose_recipe_sync(user_id)
    if not prev.get("ok"):
        return prev
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "deleted_implies": 0,
            "deleted_unions": 0,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
            "labels": prev.get("labels"),
        }

    from graph import neo4j_store as neo

    try:
        if user_id:
            rows = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL} {{user_id: $u}})-[r:{IMPLIES_REL}]->(c:{SYMBOL_LABEL})
                WHERE r.recipe_id IS NOT NULL OR coalesce(r.source, '') = $src
                DELETE r
                RETURN count(*) AS n
                """,
                u=user_id,
                src=LEARN_SOURCE,
            )
            deleted_implies = int((rows[0]["n"] if rows else 0) or 0)
            rows_u = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL} {{user_id: $u}})
                WHERE NOT (un)-[:{IMPLIES_REL}]->()
                DETACH DELETE un
                RETURN count(*) AS n
                """,
                u=user_id,
            )
        else:
            rows = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL})-[r:{IMPLIES_REL}]->(c:{SYMBOL_LABEL})
                WHERE r.recipe_id IS NOT NULL OR coalesce(r.source, '') = $src
                DELETE r
                RETURN count(*) AS n
                """,
                src=LEARN_SOURCE,
            )
            deleted_implies = int((rows[0]["n"] if rows else 0) or 0)
            rows_u = neo.run(
                f"""
                MATCH (un:{COMPOSE_UNION_LABEL})
                WHERE NOT (un)-[:{IMPLIES_REL}]->()
                DETACH DELETE un
                RETURN count(*) AS n
                """
            )
        deleted_unions = int((rows_u[0]["n"] if rows_u else 0) or 0)
        return {
            "ok": True,
            "dry_run": False,
            "deleted_implies": deleted_implies,
            "deleted_unions": deleted_unions,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
            "labels": prev.get("labels"),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "dry_run": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Purge Neo4j des COMPOSE issus de code_compose_recipes (dry-run défaut)."
    )
    parser.add_argument("--user", default=None, help="Limiter à un user_id")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Appliquer la suppression (sinon dry-run)",
    )
    args = parser.parse_args(argv)
    result = purge_compose_recipe_sync(args.user, dry_run=not args.apply)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
