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
            SELECT element, set_name FROM relation_instances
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
        return {
            "ok": True,
            "data": {
                "subsets": [
                    {"child": r["child"], "parent": r["parent"]} for r in subsets
                ],
                "instances": [
                    {"element": r["element"], "set_name": r["set_name"]}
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


def delete_decl(user_id: str, name: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import delete_decl as _neo
        return _neo(user_id, name)

    name = norm_symbol(name)
    return _delete(
        "DELETE FROM relation_decls WHERE user_id=%s AND name=%s RETURNING name",
        (user_id, name),
        {"relation": "decl", "name": name},
    )


def delete_pair(
    user_id: str, rel_name: str, left_el: str, right_el: str
) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import delete_pair as _neo
        return _neo(user_id, rel_name, left_el, right_el)

    rel_name, left_el, right_el = map(
        norm_symbol, (rel_name, left_el, right_el)
    )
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
