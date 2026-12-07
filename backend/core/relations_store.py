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



def _refuse(user_id: str, change: tuple) -> dict | None:
    """None si l'écriture peut avoir lieu. Dict HITL si contradiction."""
    from core.write_guard import guard_user_write

    try:
        return guard_user_write(user_id, change)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def add_subset(user_id: str, child: str, parent: str) -> dict:
    """child ⊆ parent"""
    child, parent = norm_symbol(child), norm_symbol(parent)
    if not child or not parent:
        return {"ok": False, "error": "child et parent requis"}
    refused = _refuse(user_id, ("subset", child, parent))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_subset as _neo
        return _neo(user_id, child, parent)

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


_POIDS_MIN = 0.0
_POIDS_MAX = 10.0
_POIDS_DEFAULT = 1.0


def _clamp_poids(p: float) -> float:
    return max(_POIDS_MIN, min(_POIDS_MAX, float(p)))


def add_instance(
    user_id: str,
    element: str,
    set_name: str,
    poids: float | None = None,
    *,
    media_uri: str | None = None,
    obs_id: str | None = None,
) -> dict:
    """element ∈ set_name"""
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return {"ok": False, "error": "element et set_name requis"}
    refused = _refuse(user_id, ("instance", element, set_name))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_instance as _neo
        return _neo(
            user_id,
            element,
            set_name,
            poids=poids,
            media_uri=media_uri,
            obs_id=obs_id,
        )

    p = _clamp_poids(poids if poids is not None else _POIDS_DEFAULT)
    media = (media_uri or "").strip() or None
    obs = (obs_id or "").strip() or None

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_instances
                (user_id, element, set_name, poids, media_uri, obs_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, element, set_name) DO UPDATE SET
                media_uri = COALESCE(EXCLUDED.media_uri, relation_instances.media_uri),
                obs_id = COALESCE(EXCLUDED.obs_id, relation_instances.obs_id)
            """,
            (user_id, element, set_name, p, media, obs),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "instance",
            "element": element,
            "set_name": set_name,
            "poids": p,
            "media_uri": media,
            "obs_id": obs,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def bump_instance(
    user_id: str,
    element: str,
    set_name: str,
    delta: float,
) -> dict:
    """Ajuste le poids de element ∈ set_name ; crée l'arête si absente."""
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return {"ok": False, "error": "element et set_name requis"}
    refused = _refuse(user_id, ("instance", element, set_name))
    if refused:
        return refused
    d = float(delta)
    if vers_neo4j():
        from graph.neo4j_store import bump_instance as _neo
        return _neo(user_id, element, set_name, d)
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT poids FROM relation_instances
            WHERE user_id = %s AND element = %s AND set_name = %s
            """,
            (user_id, element, set_name),
        ).fetchone()
        if row:
            new_p = _clamp_poids(float(row["poids"]) + d)
            conn.execute(
                """
                UPDATE relation_instances SET poids = %s
                WHERE user_id = %s AND element = %s AND set_name = %s
                """,
                (new_p, user_id, element, set_name),
            )
        else:
            new_p = _clamp_poids(_POIDS_DEFAULT + d)
            conn.execute(
                """
                INSERT INTO relation_instances (user_id, element, set_name, poids)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, element, set_name, new_p),
            )
        conn.commit()
        return {
            "ok": True,
            "relation": "instance",
            "element": element,
            "set_name": set_name,
            "poids": new_p,
            "delta": d,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def read_instance_source(user_id: str, element: str, set_name: str) -> str | None:
    """Source (``media_uri``) de element ∈ set_name.

    ``None`` si l'arête n'existe pas. Chaîne vide si elle existe sans source.
    """
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return None
    if vers_neo4j():
        return None
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT media_uri FROM relation_instances
            WHERE user_id = %s AND element = %s AND set_name = %s
            """,
            (user_id, element, set_name),
        ).fetchone()
        if not row:
            return None
        raw = row["media_uri"] if isinstance(row, dict) else row[0]
        return "" if raw is None else str(raw)
    except Exception:
        return None
    finally:
        conn.close()


def get_instance_poids(
    user_id: str, element: str, set_name: str
) -> float | None:
    """Poids de element ∈ set_name, ou None si l'arête n'existe pas."""
    if vers_neo4j():
        from graph.neo4j_store import get_instance_poids as _neo
        return _neo(user_id, element, set_name)

    element, set_name = norm_symbol(element), norm_symbol(set_name)
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT poids FROM relation_instances
            WHERE user_id = %s AND element = %s AND set_name = %s
            """,
            (user_id, element, set_name),
        ).fetchone()
        return float(row["poids"]) if row else None
    except Exception:
        return None
    finally:
        conn.close()



def add_rule(
    user_id: str, condition: str, conclusion: str, exception: str = ""
) -> dict:
    """Règle si/alors : x ∈ condition ⇒ x ∈ conclusion (sauf x ∈ exception)."""
    condition = norm_symbol(condition)
    conclusion = norm_symbol(conclusion)
    exception = norm_symbol(exception) if exception else ""
    if not condition or not conclusion:
        return {"ok": False, "error": "condition et conclusion requises"}
    if condition == conclusion:
        return {"ok": False, "error": "règle triviale (condition = conclusion)"}
    refused = _refuse(user_id, ("rule", condition, conclusion, exception))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_rule as _neo
        return _neo(user_id, condition, conclusion, exception)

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
    """Négation explicite : x ∉ A (not_instance) ou A ⊄ B (not_subset)."""
    kind = (kind or "").strip().casefold()
    left_el, right_el = norm_symbol(left_el), norm_symbol(right_el)
    if kind not in _NEG_KINDS or not left_el or not right_el:
        return {"ok": False, "error": "kind ∈ {not_instance, not_subset} + 2 symboles requis"}
    refused = _refuse(user_id, ("negative", kind, left_el, right_el))
    if refused:
        return refused
    if vers_neo4j():
        from graph.neo4j_store import add_negative as _neo
        return _neo(user_id, kind, left_el, right_el)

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


def _canon_compose_pair(a: str, b: str) -> tuple[str, str]:
    a, b = norm_symbol(a), norm_symbol(b)
    if a > b:
        a, b = b, a
    return a, b


def add_compose(
    user_id: str,
    a: str,
    b: str,
    c: str,
    *,
    poids: float | None = None,
    recipe_id: str | None = None,
    source: str = "compose",
) -> dict:
    """A ∪ B ⇒ C."""
    if vers_neo4j():
        from graph.neo4j_store import add_compose as _neo
        return _neo(
            user_id, a, b, c, poids=poids, recipe_id=recipe_id, source=source
        )

    left, right = _canon_compose_pair(a, b)
    result = norm_symbol(c)
    if not left or not right or not result:
        return {"ok": False, "error": "a, b, c requis"}
    if left == right:
        return {"ok": False, "error": "paire triviale (a = b)"}
    p = _clamp_poids(poids if poids is not None else _POIDS_DEFAULT)
    src = (source or "compose").strip() or "compose"
    rid = (recipe_id or "").strip() or None
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_composes
                (user_id, left_el, right_el, result, poids, recipe_id, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, left_el, right_el, result) DO NOTHING
            """,
            (user_id, left, right, result, p, rid, src),
        )
        conn.commit()
        return {
            "ok": True,
            "relation": "compose",
            "left_el": left,
            "right_el": right,
            "result": result,
            "poids": p,
            "recipe_id": rid,
            "source": src,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def bump_compose(
    user_id: str,
    a: str,
    b: str,
    c: str,
    delta: float,
    *,
    recipe_id: str | None = None,
    source: str = "compose",
) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import bump_compose as _neo
        return _neo(
            user_id, a, b, c, delta, recipe_id=recipe_id, source=source
        )

    left, right = _canon_compose_pair(a, b)
    result = norm_symbol(c)
    if not left or not right or not result:
        return {"ok": False, "error": "a, b, c requis"}
    if left == right:
        return {"ok": False, "error": "paire triviale (a = b)"}
    d = float(delta)
    src = (source or "compose").strip() or "compose"
    rid = (recipe_id or "").strip() or None
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT poids FROM relation_composes
            WHERE user_id = %s AND left_el = %s AND right_el = %s AND result = %s
            """,
            (user_id, left, right, result),
        ).fetchone()
        if row:
            new_p = _clamp_poids(float(row["poids"]) + d)
            conn.execute(
                """
                UPDATE relation_composes
                SET poids = %s,
                    updated_at = CURRENT_TIMESTAMP,
                    recipe_id = COALESCE(%s, recipe_id),
                    source = COALESCE(source, %s)
                WHERE user_id = %s AND left_el = %s AND right_el = %s AND result = %s
                """,
                (new_p, rid, src, user_id, left, right, result),
            )
        else:
            new_p = _clamp_poids(_POIDS_DEFAULT + d)
            conn.execute(
                """
                INSERT INTO relation_composes
                    (user_id, left_el, right_el, result, poids, recipe_id, source)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, left, right, result, new_p, rid, src),
            )
        conn.commit()
        return {
            "ok": True,
            "relation": "compose",
            "left_el": left,
            "right_el": right,
            "result": result,
            "poids": new_p,
            "delta": d,
            "recipe_id": rid,
            "source": src,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_compose(user_id: str, *, limit: int = 100) -> list[dict]:
    if vers_neo4j():
        from graph.neo4j_store import list_compose as _neo
        return _neo(user_id, limit=limit)

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT left_el, right_el, result, poids, recipe_id, source
            FROM relation_composes
            WHERE user_id = %s
            ORDER BY poids DESC, left_el, right_el, result
            LIMIT %s
            """,
            (user_id, max(1, min(int(limit), 500))),
        ).fetchall()
        out = []
        for r in rows or []:
            out.append(
                {
                    "left_el": r["left_el"],
                    "right_el": r["right_el"],
                    "result": r["result"],
                    "poids": float(r["poids"] or 1.0),
                    "recipe_id": r.get("recipe_id"),
                    "source": r.get("source") or "compose",
                }
            )
        return out
    except Exception:
        return []
    finally:
        conn.close()


def top_compose_for(
    user_id: str, symbols: list[str], *, limit: int = 6
) -> list[dict]:
    if vers_neo4j():
        from graph.neo4j_store import top_compose_for as _neo
        return _neo(user_id, symbols, limit=limit)

    wanted = {norm_symbol(s) for s in symbols if s}
    rows = list_compose(user_id, limit=200)
    if not wanted:
        return rows[:limit]
    scored: list[tuple[float, dict]] = []
    for r in rows:
        hit = 0.0
        if r["left_el"] in wanted:
            hit += 1
        if r["right_el"] in wanted:
            hit += 1
        if r["result"] in wanted:
            hit += 0.5
        if hit <= 0:
            continue
        scored.append((hit * 10 + float(r.get("poids") or 0), r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:limit]]


def add_tool_trigger(user_id: str, condition: str, tool_name: str) -> dict:
    """Déclencheur d'outil : quand le message touche `condition`, tool_name s'ajoute."""
    from core.tool_triggers import refuse_non_triggerable_tool

    condition = norm_symbol(condition)
    tool_name = (tool_name or "").strip()
    if not condition or not tool_name:
        return {"ok": False, "error": "condition et tool_name requis"}
    blocked = refuse_non_triggerable_tool(tool_name)
    if blocked:
        return blocked

    if vers_neo4j():
        from graph.neo4j_store import add_tool_trigger as _neo
        return _neo(user_id, condition, tool_name)

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO relation_tool_triggers (user_id, condition, tool_name, poids)
            VALUES (%s, %s, %s, 1.0)
            ON CONFLICT (user_id, condition, tool_name) DO NOTHING
            """,
            (user_id, condition, tool_name),
        )
        conn.commit()
        return {"ok": True, "condition": condition, "tool_name": tool_name, "poids": 1.0}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def bump_tool_trigger(
    user_id: str, condition: str, tool_name: str, delta: float
) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import bump_tool_trigger as _neo
        return _neo(user_id, condition, tool_name, delta)

    condition = norm_symbol(condition)
    tool_name = (tool_name or "").strip()
    if not condition or not tool_name:
        return {"ok": False, "error": "condition et tool_name requis"}
    d = float(delta)
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT coalesce(poids, 1.0) AS poids FROM relation_tool_triggers
            WHERE user_id = %s AND condition = %s AND tool_name = %s
            """,
            (user_id, condition, tool_name),
        ).fetchone()
        if row:
            new_p = _clamp_poids(float(row["poids"]) + d)
            conn.execute(
                """
                UPDATE relation_tool_triggers SET poids = %s
                WHERE user_id = %s AND condition = %s AND tool_name = %s
                """,
                (new_p, user_id, condition, tool_name),
            )
        else:
            new_p = _clamp_poids(_POIDS_DEFAULT + d)
            conn.execute(
                """
                INSERT INTO relation_tool_triggers
                    (user_id, condition, tool_name, poids)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, condition, tool_name, new_p),
            )
        conn.commit()
        return {
            "ok": True,
            "condition": condition,
            "tool_name": tool_name,
            "poids": new_p,
            "delta": d,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_tool_triggers(user_id: str, *, limit: int = 100) -> list[dict]:
    if vers_neo4j():
        from graph.neo4j_store import list_tool_triggers as _neo
        return _neo(user_id, limit=limit)

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT condition, tool_name, coalesce(poids, 1.0) AS poids
            FROM relation_tool_triggers
            WHERE user_id = %s
            ORDER BY poids DESC, condition, tool_name
            LIMIT %s
            """,
            (user_id, max(1, min(int(limit), 500))),
        ).fetchall()
        return [
            {
                "condition": r["condition"],
                "tool_name": r["tool_name"],
                "poids": float(r["poids"] or 1.0),
            }
            for r in rows or []
        ]
    except Exception:
        return []
    finally:
        conn.close()


def get_tool_triggers(user_id: str) -> set[tuple[str, str]]:
    if vers_neo4j():
        from graph.neo4j_store import get_tool_triggers as _neo
        return _neo(user_id)

    """Déclencheurs utilisateur : {(condition, tool_name)} — filtre poids faible."""
    out: set[tuple[str, str]] = set()
    for t in list_tool_triggers(user_id, limit=300):
        if float(t.get("poids") or 0) < 0.4:
            continue
        out.add((t["condition"], t["tool_name"]))
    return out


def get_graph(user_id: str) -> dict:
    if vers_neo4j():
        from graph.neo4j_store import get_full_graph as _neo
        return _neo(user_id)

    """Charge le graphe user (⊆, ∈, ops, decls, pairs)."""
    from core.relations_graph import get_full_graph

    return get_full_graph(user_id)

