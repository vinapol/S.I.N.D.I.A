"""Persistance des définitions C = A op B et R ⊆ A × B."""

from __future__ import annotations

from core.infer_symbols import OPS
from core.relations_store import norm_symbol
from db import get_connection
from graph.store import vers_neo4j


def _refuse(user_id: str, change: tuple) -> dict | None:
    from core.relations_store import _refuse as refuse

    return refuse(user_id, change)


def add_set_op(
    user_id: str, result: str, op: str, left: str, right: str
) -> dict:
    result, left, right = map(norm_symbol, (result, left, right))
    op = op.strip().casefold()
    if op not in OPS:
        return {"ok": False, "error": f"op invalide: {op}"}
    if not result or not left or not right:
        return {"ok": False, "error": "result, left, right requis"}
    refused = _refuse(user_id, ("set_op", result, op, left, right))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_set_op as _neo
        return _neo(user_id, result, op, left, right)
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_set_ops
              (user_id, result, op, left_set, right_set)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, result) DO UPDATE
              SET op = EXCLUDED.op,
                  left_set = EXCLUDED.left_set,
                  right_set = EXCLUDED.right_set
            """,
            (user_id, result, op, left, right),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "set_op",
            "result": result,
            "op": op,
            "left": left,
            "right": right,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def add_relation_decl(
    user_id: str,
    name: str,
    domain: str,
    codomain: str,
    *,
    allow_system: bool = False,
) -> dict:
    from core.system_relations import refuse_system_relation

    if not allow_system:
        blocked = refuse_system_relation(name)
        if blocked:
            return blocked
    name, domain, codomain = map(norm_symbol, (name, domain, codomain))
    if not name or not domain or not codomain:
        return {"ok": False, "error": "name, domain, codomain requis"}
    if not allow_system:
        blocked = refuse_system_relation(name)
        if blocked:
            return blocked
    refused = _refuse(user_id, ("decl", name, domain, codomain))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_relation_decl as _neo
        return _neo(user_id, name, domain, codomain)
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_decls (user_id, name, domain, codomain)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id, name) DO UPDATE
              SET domain = EXCLUDED.domain,
                  codomain = EXCLUDED.codomain
            """,
            (user_id, name, domain, codomain),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "decl",
            "name": name,
            "domain": domain,
            "codomain": codomain,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def add_pair(
    user_id: str,
    rel_name: str,
    left_el: str,
    right_el: str,
    *,
    allow_system: bool = False,
) -> dict:
    from core.system_relations import is_system_relation, refuse_system_relation

    if not allow_system:
        blocked = refuse_system_relation(rel_name)
        if blocked:
            return blocked
    rel_name, left_el, right_el = map(
        norm_symbol, (rel_name, left_el, right_el)
    )
    if not rel_name or not left_el or not right_el:
        return {"ok": False, "error": "rel_name, left_el, right_el requis"}
    if not allow_system:
        blocked = refuse_system_relation(rel_name)
        if blocked:
            return blocked
    refused = _refuse(user_id, ("pair", rel_name, left_el, right_el))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_pair as _neo
        out = _neo(user_id, rel_name, left_el, right_el)
    else:
        out = _add_pair_pg(user_id, rel_name, left_el, right_el)
    if out.get("ok") and is_system_relation(rel_name):
        _invalidate_route_cache_if_needed(rel_name)
    return out


def _add_pair_pg(
    user_id: str, rel_name: str, left_el: str, right_el: str
) -> dict:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_pairs
              (user_id, rel_name, left_el, right_el)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (user_id, rel_name, left_el, right_el),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "pair",
            "rel_name": rel_name,
            "left_el": left_el,
            "right_el": right_el,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _invalidate_route_cache_if_needed(rel_name: str) -> None:
    try:
        from core.system_relations import is_system_relation
        from world.intent_graph import clear_route_cache

        if is_system_relation(rel_name):
            clear_route_cache()
    except Exception:
        pass
