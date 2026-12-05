"""List / delete relations pour l'UI mémoire."""

from __future__ import annotations

from core.relations_store import norm_symbol
from db import get_connection
from graph.store import vers_neo4j


def list_relations(user_id: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import list_relations as _neo
        return _neo(user_id)

    conn = get_connection()
    try:
        subsets = conn.execute(
            """
            SELECT child, parent FROM relation_subsets
            WHERE user_id = %s ORDER BY child, parent
            """,
            (user_id,),
        ).fetchall()
        instances = conn.execute(
            """
            SELECT element, set_name, coalesce(poids, 1.0) AS poids
            FROM relation_instances
            WHERE user_id = %s ORDER BY element, set_name
            """,
            (user_id,),
        ).fetchall()
        ops = conn.execute(
            """
            SELECT result, op, left_set, right_set FROM relation_set_ops
            WHERE user_id = %s ORDER BY result
            """,
            (user_id,),
        ).fetchall()
        decls = conn.execute(
            """
            SELECT name, domain, codomain FROM relation_decls
            WHERE user_id = %s ORDER BY name
            """,
            (user_id,),
        ).fetchall()
        pairs = conn.execute(
            """
            SELECT rel_name, left_el, right_el FROM relation_pairs
            WHERE user_id = %s ORDER BY rel_name, left_el, right_el
            """,
            (user_id,),
        ).fetchall()
        try:
            composes = conn.execute(
                """
                SELECT left_el, right_el, result, poids, recipe_id, source
                FROM relation_composes
                WHERE user_id = %s
                ORDER BY poids DESC, left_el, right_el, result
                """,
                (user_id,),
            ).fetchall()
        except Exception:
            composes = []
        return {
            "ok": True,
            "data": {
                "subsets": [
                    {"child": r["child"], "parent": r["parent"]} for r in subsets
                ],
                "instances": [
                    {
                        "element": r["element"],
                        "set_name": r["set_name"],
                        "poids": float(r["poids"] or 1.0),
                    }
                    for r in instances
                ],
                "set_ops": [
                    {
                        "result": r["result"],
                        "op": r["op"],
                        "left": r["left_set"],
                        "right": r["right_set"],
                    }
                    for r in ops
                ],
                "decls": [
                    {
                        "name": r["name"],
                        "domain": r["domain"],
                        "codomain": r["codomain"],
                    }
                    for r in decls
                ],
                "pairs": [
                    {
                        "rel_name": r["rel_name"],
                        "left_el": r["left_el"],
                        "right_el": r["right_el"],
                    }
                    for r in pairs
                ],
                "composes": [
                    {
                        "left_el": r["left_el"],
                        "right_el": r["right_el"],
                        "result": r["result"],
                        "poids": float(r["poids"] or 1.0),
                        "recipe_id": r.get("recipe_id"),
                        "source": r.get("source") or "compose",
                    }
                    for r in composes
                ],
            },
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def delete_subset(user_id: str, child: str, parent: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import delete_subset as _neo
        return _neo(user_id, child, parent)

    child, parent = norm_symbol(child), norm_symbol(parent)
    return _delete(
        """
        DELETE FROM relation_subsets
        WHERE user_id=%s AND child=%s AND parent=%s RETURNING child
        """,
        (user_id, child, parent),
        {"relation": "subset", "child": child, "parent": parent},
    )


def delete_instance(user_id: str, element: str, set_name: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import delete_instance as _neo
        return _neo(user_id, element, set_name)

    element, set_name = norm_symbol(element), norm_symbol(set_name)
    return _delete(
        """
        DELETE FROM relation_instances
        WHERE user_id=%s AND element=%s AND set_name=%s RETURNING element
        """,
        (user_id, element, set_name),
        {"relation": "instance", "element": element, "set_name": set_name},
    )


def delete_set_op(user_id: str, result: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import delete_set_op as _neo
        return _neo(user_id, result)

    result = norm_symbol(result)
    return _delete(
        "DELETE FROM relation_set_ops WHERE user_id=%s AND result=%s RETURNING result",
        (user_id, result),
        {"relation": "set_op", "result": result},
    )


def delete_decl(
    user_id: str, name: str, *, allow_system: bool = False
) -> dict:
    from core.system_relations import refuse_system_relation

    if not allow_system:
        blocked = refuse_system_relation(name)
        if blocked:
            return blocked
    if vers_neo4j():
        from graph.neo4j_store import delete_decl as _neo

        return _neo(user_id, name)

    name = norm_symbol(name)
    if not allow_system:
        blocked = refuse_system_relation(name)
        if blocked:
            return blocked
    return _delete(
        "DELETE FROM relation_decls WHERE user_id=%s AND name=%s RETURNING name",
        (user_id, name),
        {"relation": "decl", "name": name},
    )


def delete_pair(
    user_id: str,
    rel_name: str,
    left_el: str,
    right_el: str,
    *,
    allow_system: bool = False,
) -> dict:
    from core.system_relations import refuse_system_relation

    if not allow_system:
        blocked = refuse_system_relation(rel_name)
        if blocked:
            return blocked
    if vers_neo4j():
        from graph.neo4j_store import delete_pair as _neo

        if not allow_system:
            blocked = refuse_system_relation(rel_name)
            if blocked:
                return blocked
        return _neo(user_id, rel_name, left_el, right_el)

    rel_name, left_el, right_el = map(
        norm_symbol, (rel_name, left_el, right_el)
    )
    if not allow_system:
        blocked = refuse_system_relation(rel_name)
        if blocked:
            return blocked
    return _delete(
        """
        DELETE FROM relation_pairs
        WHERE user_id=%s AND rel_name=%s AND left_el=%s AND right_el=%s
        RETURNING rel_name
        """,
        (user_id, rel_name, left_el, right_el),
        {
            "relation": "pair",
            "rel_name": rel_name,
            "left_el": left_el,
            "right_el": right_el,
        },
    )


def _delete(sql: str, params: tuple, meta: dict) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(sql, params).fetchone()
        if not row:
            return {"ok": False, "error": "relation introuvable"}
        conn.commit()
        return {"ok": True, **meta}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


## --- Renommage d'un symbole (correction d'orthographe, UI Phase 6) ---

# (table, colonnes symboles) — le graphe des relations vit dans 8 tables.
_REL_SYMBOL_COLS = [
    ("relation_subsets", ("child", "parent")),
    ("relation_instances", ("element", "set_name")),
    ("relation_set_ops", ("result", "left_set", "right_set")),
    ("relation_decls", ("name", "domain", "codomain")),
    ("relation_pairs", ("rel_name", "left_el", "right_el")),
]


def rename_symbol(user_id: str, ancien: str, nouveau: str) -> dict:
    """Renomme un symbole partout où il apparaît (correction de faute).

    Déterministe, sans LLM : `nouveau` passe par norm_symbol comme toute
    écriture du graphe. Retourne les remplacements par table. Rien n'est
    supprimé — une collision unique (nouveau = un autre symbole existant)
    invalide et annule tout : l'utilisateur décide d'un autre nom.
    """
    if vers_neo4j():
        from graph.neo4j_store import rename_symbol as _neo
        return _neo(user_id, ancien, nouveau)
    ancien = norm_symbol(ancien)
    nouveau = norm_symbol(nouveau)
    if not ancien or not nouveau:
        return {"ok": False, "error": "symbole vide"}
    if ancien == nouveau:
        return {"ok": False, "error": "anciennes et nouvelles écritures identiques"}

    conn = get_connection()
    try:
        changements: dict[str, int] = {}
        for table, cols in _REL_SYMBOL_COLS:
            for col in cols:
                try:
                    cur = conn.execute(
                        f"UPDATE {table} SET {col} = %s "
                        f"WHERE user_id = %s AND {col} = %s",
                        (nouveau, user_id, ancien),
                    )
                except Exception:
                    # collision d'unicité dédiée à cette colonne → abandonné
                    conn.rollback()
                    return {
                        "ok": False,
                        "error": f"« {nouveau} » entre en collision avec "
                        f"un symbole existant ({table}.{col})",
                    }
                if cur.rowcount:
                    changements[f"{table}.{col}"] = cur.rowcount
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    total = sum(changements.values())
    if not total:
        return {"ok": False, "error": f"« {ancien} » absent du graphe"}
    return {"ok": True, "data": {"ancien": ancien, "nouveau": nouveau, "changements": changements}}
