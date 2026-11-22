"""Graphe de relations ⊆ / ∈ — persistance Postgres.

Tables attendues (à créer côté SQL) :

  relation_subsets   (user_id, child, parent)   PK (user_id, child, parent)
  relation_instances (user_id, element, set_name) PK (user_id, element, set_name)
  relation_rules     (user_id, condition, conclusion, exception)
  relation_negatives (user_id, kind, left_el, right_el)

Tous les symboles passent par norm_symbol (casefold).
"""

from __future__ import annotations

from db import get_connection
from core.infer_symbols import sans_accents
from graph.store import vers_neo4j


def norm_symbol(s: str) -> str:
    """Strip + casefold + sans accent + singulier FR naïf (chats→chat, équidés→equide)."""
    t = sans_accents(s).strip().casefold()
    if len(t) > 4 and t.endswith("eaux"):
        return t[:-1]
    if len(t) > 4 and t.endswith("aux"):
        return t[:-3] + "al"
    if len(t) > 3 and t.endswith("s") and not t.endswith(("us", "is", "ss", "ois")):
        return t[:-1]
    return t



def add_subset(user_id: str, child: str, parent: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import add_subset as _neo
        return _neo(user_id, child, parent)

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
    if vers_neo4j():
        from graph.neo4j_store import add_instance as _neo
        return _neo(user_id, element, set_name)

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



def add_rule(
    user_id: str, condition: str, conclusion: str, exception: str = ""
) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import add_rule as _neo
        return _neo(user_id, condition, conclusion, exception)

    """Règle si/alors : x ∈ condition ⇒ x ∈ conclusion (sauf x ∈ exception)."""
    condition = norm_symbol(condition)
    conclusion = norm_symbol(conclusion)
    exception = norm_symbol(exception) if exception else ""
    if not condition or not conclusion:
        return {"ok": False, "error": "condition et conclusion requises"}
    if condition == conclusion:
        return {"ok": False, "error": "règle triviale (condition = conclusion)"}

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_rules (user_id, condition, conclusion, exception)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id, condition, conclusion, exception) DO NOTHING
            """,
            (user_id, condition, conclusion, exception),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "rule",
            "condition": condition,
            "conclusion": conclusion,
            "exception": exception,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


_NEG_KINDS = frozenset({"not_instance", "not_subset"})


def add_negative(user_id: str, kind: str, left_el: str, right_el: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import add_negative as _neo
        return _neo(user_id, kind, left_el, right_el)

    """Négation explicite : x ∉ A (not_instance) ou A ⊄ B (not_subset)."""
    kind = (kind or "").strip().casefold()
    left_el, right_el = norm_symbol(left_el), norm_symbol(right_el)
    if kind not in _NEG_KINDS or not left_el or not right_el:
        return {"ok": False, "error": "kind ∈ {not_instance, not_subset} + 2 symboles requis"}

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_negatives (user_id, kind, left_el, right_el)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id, kind, left_el, right_el) DO NOTHING
            """,
            (user_id, kind, left_el, right_el),
        )
        conn.commit()
        return {"ok": True, "relation": kind, "kind": kind, "left_el": left_el, "right_el": right_el}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def add_tool_trigger(user_id: str, condition: str, tool_name: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import add_tool_trigger as _neo
        return _neo(user_id, condition, tool_name)

    """Déclencheur d'outil : quand le message touche `condition`, tool_name s'ajoute."""
    condition = norm_symbol(condition)
    tool_name = (tool_name or "").strip()
    if not condition or not tool_name:
        return {"ok": False, "error": "condition et tool_name requis"}

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_tool_triggers (user_id, condition, tool_name)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, condition, tool_name) DO NOTHING
            """,
            (user_id, condition, tool_name),
        )
        conn.commit()
        return {"ok": True, "condition": condition, "tool_name": tool_name}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def get_tool_triggers(user_id: str) -> set[tuple[str, str]]:
    if vers_neo4j():
        from graph.neo4j_store import get_tool_triggers as _neo
        return _neo(user_id)

    """Déclencheurs utilisateur : {(condition, tool_name)}."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT condition, tool_name
            FROM relation_tool_triggers WHERE user_id=%s
            """,
            (user_id,),
        ).fetchall()
        return {(r["condition"], r["tool_name"]) for r in rows}
    except Exception:
        return set()
    finally:
        conn.close()


def get_graph(user_id: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import get_full_graph as _neo
        return _neo(user_id)

    """Charge le graphe user (⊆, ∈, ops, decls, pairs)."""
    from core.relations_graph import get_full_graph

    return get_full_graph(user_id)

