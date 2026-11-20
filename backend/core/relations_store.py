"""Graphe de relations ⊆ / ∈ — persistance Postgres.

Tables attendues (à créer côté SQL) :

  relation_subsets   (user_id, child, parent)   PK (user_id, child, parent)
  relation_instances (user_id, element, set_name) PK (user_id, element, set_name)

Tous les symboles passent par norm_symbol (casefold).
"""

from __future__ import annotations

from db import get_connection


def norm_symbol(s: str) -> str:
    """Strip + casefold + singulier FR naïf (chats→chat)."""
    t = s.strip().casefold()
    if len(t) > 3 and t.endswith("s") and not t.endswith(("us", "is", "ss", "ois")):
        return t[:-1]
    return t



def add_subset(user_id: str, child: str, parent: str) -> dict:
    """child ⊆ parent"""
    child, parent = norm_symbol(child), norm_symbol(parent)
    if not child or not parent:
        return {"ok": False, "error": "child et parent requis"}

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_subsets (user_id, child, parent)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, child, parent) DO NOTHING
            """,
            (user_id, child, parent),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "subset",
            "child": child,
            "parent": parent,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def add_instance(user_id: str, element: str, set_name: str) -> dict:
    """element ∈ set_name"""
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return {"ok": False, "error": "element et set_name requis"}

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_instances (user_id, element, set_name)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, element, set_name) DO NOTHING
            """,
            (user_id, element, set_name),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "instance",
            "element": element,
            "set_name": set_name,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()



def get_graph(user_id: str) -> dict:
    """Charge le graphe user (⊆, ∈, ops, decls, pairs)."""
    from core.relations_graph import get_full_graph

    return get_full_graph(user_id)

