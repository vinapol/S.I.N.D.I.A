"""Backend Neo4j du graphe de relations (Phase 5).

Miroir de l'abstraction core/relations_* : mêmes signatures, mêmes dicts
retournés. Le cœur déterministe n'importera jamais ce module — seuls les
points de persistance (relations_store, relations_ops, relations_graph,
relations_manage) y renvoient quand RELATIONS_BACKEND=neo4j.

Modèle :
  (:Symbole {user_id, nom})
  -[:SUBSET]->     child ⊆ parent
  -[:INSTANCE]->   element ∈ set
  -[:PAIR {rel}]-> (left, right) ∈ rel
  (:SetOp    {user_id, result, op, left_set, right_set})
  (:Decl     {user_id, name, domain, codomain})
  (:Regle    {user_id, condition, conclusion, exception})
  (:Negatif  {user_id, kind, gauche, droite})
  (:Trigger  {user_id, condition, tool_name})
  (condition)-[:REGLE]->(conclusion)   // pour les chaînes causales Cypher
  (:ComposeUnion {user_id, a, b})      // paire canonique a <= b
    -[:IMPLIES {poids, recipe_id?, source}]-> (:Symbole)  // A ∪ B ⇒ C
  (:Symbole)-[:COMPOSE_IN]->(:ComposeUnion)
"""

from __future__ import annotations

import os

from pathlib import Path

from dotenv import load_dotenv

from core.relations_store import norm_symbol

_driver = None
_contraintes = False


def _credentials() -> tuple[str, str, str]:
    """URI, utilisateur, mot de passe — uniquement depuis l'environnement.

    Aucun secret codé en dur. ``NEO4J_PASSWORD`` doit correspondre au mot de
    passe qui a initialisé le volume (``NEO4J_AUTH`` dans docker-compose,
    défaut local ``sindia``, voir ``.env.example``).
    """
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not password:
        raise ConnectionError(
            "NEO4J_PASSWORD est vide. Le renseigner dans backend/.env "
            "(même valeur que docker-compose, voir .env.example)."
        )
    return uri, user, password


def get_driver():
    """Driver Bolt en singleton ; erreur explicite si Neo4j injoignable."""
    global _driver
    from neo4j import GraphDatabase

    uri, user, password = _credentials()
    if _driver is None:
        _driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        _driver.verify_connectivity()
    except Exception as e:
        _driver = None
        raise ConnectionError(f"Neo4j injoignable sur {uri} : {e}") from e
    return _driver


def close_driver() -> None:
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None


def run(cypher: str, **params) -> list[dict]:
    driver = get_driver()
    records, _, _ = driver.execute_query(cypher, database_="neo4j", **params)
    return [dict(r.data()) for r in records]


def _assurer_contraintes() -> None:
    global _contraintes
    if _contraintes:
        return
    run(
        "CREATE CONSTRAINT symbole_unique IF NOT EXISTS "
        "FOR (s:Symbole) REQUIRE (s.user_id, s.nom) IS UNIQUE"
    )
    run(
        "CREATE INDEX symbole_user IF NOT EXISTS FOR (s:Symbole) ON (s.user_id)"
    )
    _contraintes = True


def _fail(e: Exception) -> dict:
    return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------- écritures

def add_subset(user_id: str, child: str, parent: str) -> dict:
    child, parent = norm_symbol(child), norm_symbol(parent)
    if not child or not parent:
        return {"ok": False, "error": "child et parent requis"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (a:Symbole {user_id: $u, nom: $c})
            MERGE (b:Symbole {user_id: $u, nom: $p})
            MERGE (a)-[:SUBSET]->(b)
            """,
            u=user_id, c=child, p=parent,
        )
        return {"ok": True, "relation": "subset", "child": child, "parent": parent}
    except Exception as e:
        return _fail(e)


def add_instance(
    user_id: str,
    element: str,
    set_name: str,
    poids: float | None = None,
    *,
    media_uri: str | None = None,
    obs_id: str | None = None,
) -> dict:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return {"ok": False, "error": "element et set_name requis"}
    p = max(0.0, min(10.0, float(poids if poids is not None else 1.0)))
    media = (media_uri or "").strip() or None
    obs = (obs_id or "").strip() or None
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (a:Symbole {user_id: $u, nom: $e})
            MERGE (b:Symbole {user_id: $u, nom: $s})
            MERGE (a)-[r:INSTANCE]->(b)
            ON CREATE SET r.poids = $p
            WITH a, r
            SET r.media_uri = coalesce($media, r.media_uri),
                r.obs_id = coalesce($obs, r.obs_id),
                a.media_uri = coalesce($media, a.media_uri),
                a.obs_id = coalesce($obs, a.obs_id)
            """,
            u=user_id, e=element, s=set_name, p=p, media=media, obs=obs,
        )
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
        return _fail(e)


def bump_instance(
    user_id: str, element: str, set_name: str, delta: float
) -> dict:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    if not element or not set_name:
        return {"ok": False, "error": "element et set_name requis"}
    d = float(delta)
    try:
        _assurer_contraintes()
        rows = run(
            """
            MERGE (a:Symbole {user_id: $u, nom: $e})
            MERGE (b:Symbole {user_id: $u, nom: $s})
            MERGE (a)-[r:INSTANCE]->(b)
            ON CREATE SET r.poids = 1.0
            WITH r
            SET r.poids = CASE
                WHEN coalesce(r.poids, 1.0) + $d < 0 THEN 0.0
                WHEN coalesce(r.poids, 1.0) + $d > 10 THEN 10.0
                ELSE coalesce(r.poids, 1.0) + $d
            END
            RETURN r.poids AS poids
            """,
            u=user_id, e=element, s=set_name, d=d,
        )
        new_p = float((rows[0]["poids"] if rows else 1.0) or 1.0)
        return {
            "ok": True,
            "relation": "instance",
            "element": element,
            "set_name": set_name,
            "poids": new_p,
            "delta": d,
        }
    except Exception as e:
        return _fail(e)


def get_instance_poids(
    user_id: str, element: str, set_name: str
) -> float | None:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    try:
        rows = run(
            """
            MATCH (a:Symbole {user_id: $u, nom: $e})-[r:INSTANCE]->(b:Symbole {nom: $s})
            RETURN coalesce(r.poids, 1.0) AS poids
            """,
            u=user_id, e=element, s=set_name,
        )
        if not rows:
            return None
        return float(rows[0]["poids"])
    except Exception:
        return None


def add_pair(user_id: str, rel_name: str, left_el: str, right_el: str) -> dict:
    rel_name, left_el, right_el = map(norm_symbol, (rel_name, left_el, right_el))
    if not rel_name or not left_el or not right_el:
        return {"ok": False, "error": "rel_name, left_el, right_el requis"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (a:Symbole {user_id: $u, nom: $l})
            MERGE (b:Symbole {user_id: $u, nom: $r})
            MERGE (a)-[:PAIR {rel: $rel}]->(b)
            """,
            u=user_id, l=left_el, r=right_el, rel=rel_name,
        )
        return {"ok": True, "relation": "pair", "rel_name": rel_name,
                "left_el": left_el, "right_el": right_el}
    except Exception as e:
        return _fail(e)


def add_set_op(user_id: str, result: str, op: str, left: str, right: str) -> dict:
    from core.infer_symbols import OPS

    result, left, right = map(norm_symbol, (result, left, right))
    op = op.strip().casefold()
    if op not in OPS:
        return {"ok": False, "error": f"op invalide: {op}"}
    if not result or not left or not right:
        return {"ok": False, "error": "result, left, right requis"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (o:SetOp {user_id: $u, result: $r})
            SET o.op = $op, o.left_set = $l, o.right_set = $rt
            """,
            u=user_id, r=result, op=op, l=left, rt=right,
        )
        return {"ok": True, "relation": "set_op", "result": result,
                "op": op, "left": left, "right": right}
    except Exception as e:
        return _fail(e)


def add_relation_decl(user_id: str, name: str, domain: str, codomain: str) -> dict:
    name, domain, codomain = map(norm_symbol, (name, domain, codomain))
    if not name or not domain or not codomain:
        return {"ok": False, "error": "name, domain, codomain requis"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (o:Decl {user_id: $u, name: $n})
            SET o.domain = $d, o.codomain = $cd
            """,
            u=user_id, n=name, d=domain, cd=codomain,
        )
        return {"ok": True, "relation": "decl", "name": name,
                "domain": domain, "codomain": codomain}
    except Exception as e:
        return _fail(e)


def add_rule(user_id: str, condition: str, conclusion: str, exception: str = "") -> dict:
    condition = norm_symbol(condition)
    conclusion = norm_symbol(conclusion)
    exception = norm_symbol(exception) if exception else ""
    if not condition or not conclusion:
        return {"ok": False, "error": "condition et conclusion requises"}
    if condition == conclusion:
        return {"ok": False, "error": "règle triviale (condition = conclusion)"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (a:Symbole {user_id: $u, nom: $c})
            MERGE (b:Symbole {user_id: $u, nom: $k})
            MERGE (a)-[r:REGLE {exception: $x}]->(b)
            """,
            u=user_id, c=condition, k=conclusion, x=exception,
        )
        return {"ok": True, "relation": "rule", "condition": condition,
                "conclusion": conclusion, "exception": exception}
    except Exception as e:
        return _fail(e)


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
    """A ∪ B ⇒ C avec poids sur IMPLIES."""
    left, right = _canon_compose_pair(a, b)
    result = norm_symbol(c)
    if not left or not right or not result:
        return {"ok": False, "error": "a, b, c requis"}
    if left == right:
        return {"ok": False, "error": "paire triviale (a = b)"}
    p = max(0.0, min(10.0, float(poids if poids is not None else 1.0)))
    src = (source or "compose").strip() or "compose"
    rid = (recipe_id or "").strip() or None
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (sa:Symbole {user_id: $u, nom: $a})
            MERGE (sb:Symbole {user_id: $u, nom: $b})
            MERGE (sc:Symbole {user_id: $u, nom: $c})
            MERGE (un:ComposeUnion {user_id: $u, a: $a, b: $b})
            MERGE (sa)-[:COMPOSE_IN]->(un)
            MERGE (sb)-[:COMPOSE_IN]->(un)
            MERGE (un)-[r:IMPLIES]->(sc)
            ON CREATE SET r.poids = $p, r.source = $src, r.recipe_id = $rid
            ON MATCH SET
              r.source = coalesce(r.source, $src),
              r.recipe_id = coalesce($rid, r.recipe_id)
            """,
            u=user_id, a=left, b=right, c=result, p=p, src=src, rid=rid,
        )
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
        return _fail(e)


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
    left, right = _canon_compose_pair(a, b)
    result = norm_symbol(c)
    if not left or not right or not result:
        return {"ok": False, "error": "a, b, c requis"}
    if left == right:
        return {"ok": False, "error": "paire triviale (a = b)"}
    d = float(delta)
    src = (source or "compose").strip() or "compose"
    rid = (recipe_id or "").strip() or None
    try:
        _assurer_contraintes()
        rows = run(
            """
            MERGE (sa:Symbole {user_id: $u, nom: $a})
            MERGE (sb:Symbole {user_id: $u, nom: $b})
            MERGE (sc:Symbole {user_id: $u, nom: $c})
            MERGE (un:ComposeUnion {user_id: $u, a: $a, b: $b})
            MERGE (sa)-[:COMPOSE_IN]->(un)
            MERGE (sb)-[:COMPOSE_IN]->(un)
            MERGE (un)-[r:IMPLIES]->(sc)
            ON CREATE SET r.poids = 1.0, r.source = $src, r.recipe_id = $rid
            WITH r
            SET r.poids = CASE
                WHEN coalesce(r.poids, 1.0) + $d < 0 THEN 0.0
                WHEN coalesce(r.poids, 1.0) + $d > 10 THEN 10.0
                ELSE coalesce(r.poids, 1.0) + $d
            END,
            r.source = coalesce(r.source, $src),
            r.recipe_id = coalesce($rid, r.recipe_id)
            RETURN r.poids AS poids
            """,
            u=user_id, a=left, b=right, c=result, d=d, src=src, rid=rid,
        )
        new_p = float((rows[0]["poids"] if rows else 1.0) or 1.0)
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
        return _fail(e)


def list_compose(user_id: str, *, limit: int = 100) -> list[dict]:
    try:
        rows = run(
            """
            MATCH (un:ComposeUnion {user_id: $u})-[r:IMPLIES]->(c:Symbole)
            RETURN un.a AS left_el, un.b AS right_el, c.nom AS result,
                   coalesce(r.poids, 1.0) AS poids,
                   r.recipe_id AS recipe_id,
                   r.source AS source
            ORDER BY coalesce(r.poids, 1.0) DESC, un.a, un.b, c.nom
            LIMIT $lim
            """,
            u=user_id, lim=max(1, min(int(limit), 500)),
        )
        return [
            {
                "left_el": r["left_el"],
                "right_el": r["right_el"],
                "result": r["result"],
                "poids": float(r.get("poids") or 1.0),
                "recipe_id": r.get("recipe_id") or None,
                "source": r.get("source") or "compose",
            }
            for r in rows
        ]
    except Exception:
        return []


def top_compose_for(
    user_id: str, symbols: list[str], *, limit: int = 6
) -> list[dict]:
    """Règles dont A ou B intersecte ``symbols``, triées par poids."""
    wanted = {norm_symbol(s) for s in symbols if s}
    if not wanted:
        return list_compose(user_id, limit=limit)[:limit]
    rows = list_compose(user_id, limit=200)
    scored: list[tuple[float, dict]] = []
    for r in rows:
        hit = 0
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


_NEG_KINDS = frozenset({"not_instance", "not_subset"})


def add_negative(user_id: str, kind: str, left_el: str, right_el: str) -> dict:
    kind = (kind or "").strip().casefold()
    left_el, right_el = norm_symbol(left_el), norm_symbol(right_el)
    if kind not in _NEG_KINDS or not left_el or not right_el:
        return {"ok": False, "error": "kind ∈ {not_instance, not_subset} + 2 symboles requis"}
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (n:Negatif {user_id: $u, kind: $k, gauche: $l, droite: $r})
            """,
            u=user_id, k=kind, l=left_el, r=right_el,
        )
        return {"ok": True, "relation": kind, "kind": kind,
                "left_el": left_el, "right_el": right_el}
    except Exception as e:
        return _fail(e)


def add_tool_trigger(user_id: str, condition: str, tool_name: str) -> dict:
    from core.tool_triggers import refuse_non_triggerable_tool

    condition = norm_symbol(condition)
    tool_name = (tool_name or "").strip()
    if not condition or not tool_name:
        return {"ok": False, "error": "condition et tool_name requis"}
    blocked = refuse_non_triggerable_tool(tool_name)
    if blocked:
        return blocked
    try:
        _assurer_contraintes()
        run(
            """
            MERGE (t:Trigger {user_id: $u, condition: $c, tool_name: $t})
            ON CREATE SET t.poids = 1.0
            """,
            u=user_id, c=condition, t=tool_name,
        )
        return {
            "ok": True,
            "condition": condition,
            "tool_name": tool_name,
            "poids": 1.0,
        }
    except Exception as e:
        return _fail(e)


def bump_tool_trigger(
    user_id: str, condition: str, tool_name: str, delta: float
) -> dict:
    condition = norm_symbol(condition)
    tool_name = (tool_name or "").strip()
    if not condition or not tool_name:
        return {"ok": False, "error": "condition et tool_name requis"}
    d = float(delta)
    try:
        _assurer_contraintes()
        rows = run(
            """
            MERGE (t:Trigger {user_id: $u, condition: $c, tool_name: $t})
            ON CREATE SET t.poids = 1.0
            WITH t
            SET t.poids = CASE
                WHEN coalesce(t.poids, 1.0) + $d < 0 THEN 0.0
                WHEN coalesce(t.poids, 1.0) + $d > 10 THEN 10.0
                ELSE coalesce(t.poids, 1.0) + $d
            END
            RETURN t.poids AS poids
            """,
            u=user_id, c=condition, t=tool_name, d=d,
        )
        new_p = float((rows[0]["poids"] if rows else 1.0) or 1.0)
        return {
            "ok": True,
            "condition": condition,
            "tool_name": tool_name,
            "poids": new_p,
            "delta": d,
        }
    except Exception as e:
        return _fail(e)


def list_tool_triggers(user_id: str, *, limit: int = 100) -> list[dict]:
    try:
        rows = run(
            """
            MATCH (t:Trigger {user_id: $u})
            RETURN t.condition AS condition, t.tool_name AS tool_name,
                   coalesce(t.poids, 1.0) AS poids
            ORDER BY coalesce(t.poids, 1.0) DESC, t.condition, t.tool_name
            LIMIT $lim
            """,
            u=user_id, lim=max(1, min(int(limit), 500)),
        )
        return [
            {
                "condition": r["condition"],
                "tool_name": r["tool_name"],
                "poids": float(r.get("poids") or 1.0),
            }
            for r in rows
        ]
    except Exception:
        return []


# ------------------------------------------------------------------ lectures

def get_tool_triggers(user_id: str) -> set[tuple[str, str]]:
    try:
        rows = list_tool_triggers(user_id, limit=300)
        return {
            (r["condition"], r["tool_name"])
            for r in rows
            if float(r.get("poids") or 0) >= 0.4
        }
    except Exception:
        return set()


def get_full_graph(user_id: str) -> dict:
    try:
        _assurer_contraintes()
        liens = run(
            """
            MATCH (a:Symbole {user_id: $u})-[r:SUBSET|INSTANCE|PAIR]->(b:Symbole)
            RETURN type(r) AS t, coalesce(r.rel, '') AS rel,
                   a.nom AS gauche, b.nom AS droite,
                   coalesce(r.poids, 1.0) AS poids
            """,
            u=user_id,
        )
        setops = run(
            "MATCH (o:SetOp {user_id: $u}) "
            "RETURN o.result AS result, o.op AS op, o.left_set AS l, o.right_set AS r",
            u=user_id,
        )
        decls = run(
            "MATCH (o:Decl {user_id: $u}) "
            "RETURN o.name AS name, o.domain AS d, o.codomain AS cd",
            u=user_id,
        )
        regles = run(
            "MATCH (a:Symbole {user_id: $u})-[r:REGLE]->(b:Symbole) "
            "RETURN a.nom AS c, b.nom AS k, r.exception AS x",
            u=user_id,
        )
        negatifs = run(
            "MATCH (n:Negatif {user_id: $u}) "
            "RETURN n.kind AS kind, n.gauche AS l, n.droite AS r",
            u=user_id,
        )
        composes = list_compose(user_id, limit=500)
    except Exception as e:
        raise RuntimeError(f"lecture graphe Neo4j impossible : {e}") from e

    instances_w = [
        {
            "element": r["gauche"],
            "set_name": r["droite"],
            "poids": float(r.get("poids") or 1.0),
        }
        for r in liens
        if r["t"] == "INSTANCE"
    ]
    return {
        "subsets": {(r["gauche"], r["droite"]) for r in liens if r["t"] == "SUBSET"},
        "instances": {(r["gauche"], r["droite"]) for r in liens if r["t"] == "INSTANCE"},
        "instances_weighted": instances_w,
        "set_ops": {(r["result"], r["op"], r["l"], r["r"]) for r in setops},
        "decls": {(r["name"], r["d"], r["cd"]) for r in decls},
        "pairs": {(r["rel"], r["gauche"], r["droite"]) for r in liens if r["t"] == "PAIR"},
        "rules": {(r["c"], r["k"], r["x"] or "") for r in regles},
        "negatives": {(r["kind"], r["l"], r["r"]) for r in negatifs},
        "composes": composes,
    }


def list_relations(user_id: str) -> dict:
    """Parité avec memory/relations_manage.list_relations (UI)."""
    try:
        g = get_full_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {
        "ok": True,
        "data": {
            "subsets": [{"child": c, "parent": p} for c, p in sorted(g["subsets"])],
            "instances": [
                {
                    "element": w["element"],
                    "set_name": w["set_name"],
                    "poids": w.get("poids", 1.0),
                }
                for w in sorted(
                    g.get("instances_weighted")
                    or [
                        {"element": e, "set_name": s, "poids": 1.0}
                        for e, s in g["instances"]
                    ],
                    key=lambda x: (x["element"], x["set_name"]),
                )
            ],
            "set_ops": [
                {"result": r, "op": o, "left": l, "right": rt}
                for r, o, l, rt in sorted(g["set_ops"])
            ],
            "decls": [
                {"name": n, "domain": d, "codomain": cd}
                for n, d, cd in sorted(g["decls"])
            ],
            "pairs": [
                {"rel_name": rel, "left_el": l, "right_el": rt}
                for rel, l, rt in sorted(g["pairs"])
            ],
            "composes": list(g.get("composes") or []),
        },
    }


# ------------------------------------------------------------------- deletes

def delete_subset(user_id: str, child: str, parent: str) -> dict:
    child, parent = norm_symbol(child), norm_symbol(parent)
    return _supprimer(
        """
        MATCH (a:Symbole {user_id: $u, nom: $c})-[r:SUBSET]->(b:Symbole {nom: $p})
        DELETE r RETURN a.nom AS child
        """,
        u=user_id, c=child, p=parent,
        meta={"relation": "subset", "child": child, "parent": parent},
    )


def delete_instance(user_id: str, element: str, set_name: str) -> dict:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    return _supprimer(
        """
        MATCH (a:Symbole {user_id: $u, nom: $e})-[r:INSTANCE]->(b:Symbole {nom: $s})
        DELETE r RETURN a.nom AS element
        """,
        u=user_id, e=element, s=set_name,
        meta={"relation": "instance", "element": element, "set_name": set_name},
    )


def delete_set_op(user_id: str, result: str) -> dict:
    result = norm_symbol(result)
    return _supprimer(
        "MATCH (o:SetOp {user_id: $u, result: $r}) DETACH DELETE o RETURN o.result AS result",
        u=user_id, r=result,
        meta={"relation": "set_op", "result": result},
    )


def delete_decl(user_id: str, name: str) -> dict:
    name = norm_symbol(name)
    return _supprimer(
        "MATCH (o:Decl {user_id: $u, name: $n}) DETACH DELETE o RETURN o.name AS name",
        u=user_id, n=name,
        meta={"relation": "decl", "name": name},
    )


def delete_pair(user_id: str, rel_name: str, left_el: str, right_el: str) -> dict:
    rel_name, left_el, right_el = map(norm_symbol, (rel_name, left_el, right_el))
    # WITH avant DELETE : Neo4j refuse RETURN sur une relation déjà effacée.
    return _supprimer(
        """
        MATCH (a:Symbole {user_id: $u, nom: $l})-[r:PAIR {rel: $rel}]->(b:Symbole {nom: $rt})
        WITH r, r.rel AS rel_name
        DELETE r
        RETURN rel_name
        """,
        u=user_id, l=left_el, rt=right_el, rel=rel_name,
        meta={"relation": "pair", "rel_name": rel_name,
              "left_el": left_el, "right_el": right_el},
    )


def _supprimer(cypher: str, meta: dict, **params) -> dict:
    try:
        rows = run(cypher, **params)
    except Exception as e:
        return _fail(e)
    if not rows:
        return {"ok": False, "error": "relation introuvable"}
    return {"ok": True, **meta}


# ---------------------------------------------------------------- renommage

def rename_symbol(user_id: str, ancien: str, nouveau: str) -> dict:
    """Renomme un symbole partout où il apparaît (parité relations_manage).

    miroir PG (memory/relations_manage._REL_SYMBOL_COLS) — un seul nœud
    :Symbole couvre subsets.child/parent, instances.element/set_name et
    pairs.left_el/right_el ; SetOp et Decl portent leurs noms en propriétés.
    Transaction unique : collision (le nouveau nom existe déjà) → tout
    annulé. Ni Negatif ni Trigger ne sont touchés, comme côté Postgres —
    les arêtes REGLE suivent le nœud renommé automatiquement.
    """
    ancien, nouveau = norm_symbol(ancien), norm_symbol(nouveau)
    if not ancien or not nouveau:
        return {"ok": False, "error": "symbole vide"}
    if ancien == nouveau:
        return {"ok": False, "error": "anciennes et nouvelles écritures identiques"}
    try:
        _assurer_contraintes()
        with get_driver().session(database="neo4j") as session:
            return session.execute_write(_rename_tx, user_id, ancien, nouveau)
    except _Collision as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return _fail(e)


class _Collision(Exception):
    """Le nouveau nom existe déjà : tout le renommage est annulé."""


def _rename_tx(tx, u: str, ancien: str, nouveau: str) -> dict:
    # collisions avant toute écriture (raise → rollback complet)
    if tx.run(
        "MATCH (s:Symbole {user_id: $u, nom: $n}) RETURN count(s) AS c",
        u=u, n=nouveau,
    ).single()["c"]:
        raise _Collision(
            f"« {nouveau} » entre en collision avec un symbole existant"
        )
    if tx.run(
        "MATCH (o:SetOp {user_id: $u, result: $n}) RETURN count(o) AS c",
        u=u, n=nouveau,
    ).single()["c"]:
        raise _Collision(
            f"« {nouveau} » entre en collision avec un symbole existant "
            "(relation_set_ops.result)"
        )
    if tx.run(
        "MATCH (o:Decl {user_id: $u, name: $n}) RETURN count(o) AS c",
        u=u, n=nouveau,
    ).single()["c"]:
        raise _Collision(
            f"« {nouveau} » entre en collision avec un symbole existant "
            "(relation_decls.name)"
        )
    dup = tx.run(
        """
        MATCH (a:Symbole {user_id: $u})-[p:PAIR {rel: $a}]->(b)
        MATCH (a)-[:PAIR {rel: $n}]->(b)
        RETURN count(*) AS c
        """,
        u=u, a=ancien, n=nouveau,
    ).single()["c"]
    if dup:
        raise _Collision(
            f"« {nouveau} » entre en collision avec un symbole existant "
            "(relation_pairs.rel_name)"
        )

    # décompte par (table.col) pour le retour, comme la branche PG
    def _c(query: str) -> int:
        return tx.run(query, u=u, a=ancien).single()["c"]

    changements: dict[str, int] = {}
    for cle, query in {
        "relation_subsets.child":
            "MATCH (s:Symbole {user_id: $u, nom: $a})-[:SUBSET]->() "
            "RETURN count(*) AS c",
        "relation_subsets.parent":
            "MATCH (:Symbole {user_id: $u})-[:SUBSET]->(s) WHERE s.nom = $a "
            "RETURN count(*) AS c",
        "relation_instances.element":
            "MATCH (s:Symbole {user_id: $u, nom: $a})-[:INSTANCE]->() "
            "RETURN count(*) AS c",
        "relation_instances.set_name":
            "MATCH (:Symbole {user_id: $u})-[:INSTANCE]->(s) WHERE s.nom = $a "
            "RETURN count(*) AS c",
        "relation_set_ops.result":
            "MATCH (o:SetOp {user_id: $u, result: $a}) RETURN count(o) AS c",
        "relation_set_ops.left_set":
            "MATCH (o:SetOp {user_id: $u, left_set: $a}) RETURN count(o) AS c",
        "relation_set_ops.right_set":
            "MATCH (o:SetOp {user_id: $u, right_set: $a}) RETURN count(o) AS c",
        "relation_decls.name":
            "MATCH (o:Decl {user_id: $u, name: $a}) RETURN count(o) AS c",
        "relation_decls.domain":
            "MATCH (o:Decl {user_id: $u, domain: $a}) RETURN count(o) AS c",
        "relation_decls.codomain":
            "MATCH (o:Decl {user_id: $u, codomain: $a}) RETURN count(o) AS c",
        "relation_pairs.left_el":
            "MATCH (s:Symbole {user_id: $u, nom: $a})-[:PAIR]->() "
            "RETURN count(*) AS c",
        "relation_pairs.right_el":
            "MATCH (:Symbole {user_id: $u})-[:PAIR]->(s) WHERE s.nom = $a "
            "RETURN count(*) AS c",
        "relation_pairs.rel_name":
            "MATCH (:Symbole {user_id: $u})-[r:PAIR]->() WHERE r.rel = $a "
            "RETURN count(*) AS c",
    }.items():
        n = _c(query)
        if n:
            changements[cle] = n

    if not changements:
        raise ValueError(f"« {ancien} » absent du graphe")

    # écritures : un nœud = un SET (child/parent/element/… suivent) ;
    # PAIR porte rel sur l'arête, SetOp/Decl sur leurs propriétés.
    tx.run(
        "MATCH (s:Symbole {user_id: $u, nom: $a}) SET s.nom = $n",
        u=u, a=ancien, n=nouveau,
    )
    for label, props in (("SetOp", ("result", "left_set", "right_set")),
                         ("Decl", ("name", "domain", "codomain"))):
        for prop in props:
            tx.run(
                f"MATCH (o:{label} {{user_id: $u}}) WHERE o.{prop} = $a "
                f"SET o.{prop} = $n",
                u=u, a=ancien, n=nouveau,
            )
    tx.run(
        "MATCH (:Symbole {user_id: $u})-[r:PAIR]->() WHERE r.rel = $a "
        "SET r.rel = $n",
        u=u, a=ancien, n=nouveau,
    )
    return {
        "ok": True,
        "data": {"ancien": ancien, "nouveau": nouveau, "changements": changements},
    }


# ------------------------------------------------- requêtes Cypher longues

def chemins_transitifs(
    user_id: str, min_hops: int = 3, max_hops: int = 10, limit: int = 100,
) -> dict:
    """Transitivités longues (≥ min_hops sauts) : SUBSET|INSTANCE enchaînés.

    C'est là que Cypher écrase le moteur Python : le close_* d'infer.py
    ferme tout à chaque tour, une requête de chemin le fait en une passe.
    """
    try:
        paths = run(
            """
            MATCH p = (a:Symbole {user_id: $u})
                    -[:SUBSET|INSTANCE*%d..%d]->(b:Symbole)
            RETURN a.nom AS source, b.nom AS cible, length(p) AS hops,
                   [n IN nodes(p) | n.nom] AS chemin
            ORDER BY hops, source, cible
            LIMIT $limit
            """ % (min_hops, max_hops),
            u=user_id, limit=limit,
        )
        return {"ok": True, "data": paths}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def chaines_causales(user_id: str, max_len: int = 5, limit: int = 50) -> dict:
    """Chaînes causales : A -[:REGLE]-> B -[:REGLE]-> C (implications en chaîne)."""
    try:
        paths = run(
            """
            MATCH p = (a:Symbole {user_id: $u})-[:REGLE*1..%d]->(b:Symbole)
            RETURN a.nom AS source, b.nom AS cible, length(p) AS profondeur,
                   [n IN nodes(p) | n.nom] AS chaine
            ORDER BY profondeur, source
            LIMIT $limit
            """ % max_len,
            u=user_id, limit=limit,
        )
        return {"ok": True, "data": paths}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def membres_derivees(user_id: str, max_hops: int = 20) -> dict:
    """Fermeture transitive ∈ via Cypher : élement ∈ S (chemin *)."""
    try:
        rows = run(
            """
            MATCH (e:Symbole {user_id: $u})-[:INSTANCE]->(x:Symbole)
            MATCH (x)-[:SUBSET*0..%d]->(y:Symbole)
            RETURN DISTINCT e.nom AS element, y.nom AS set_name
            UNION
            MATCH (e:Symbole {user_id: $u})-[:INSTANCE]->(y:Symbole)
            RETURN DISTINCT e.nom AS element, y.nom AS set_name
            """ % max_hops,
            u=user_id,
        )
        return {"ok": True, "data": {(r["element"], r["set_name"]) for r in rows}}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# Relations AST issues de l'exploration code — bruit massif pour le world model.
AST_PAIR_RELS = frozenset({"definit_fonction", "definit_methode", "importe"})


def preview_noise_pairs(user_id: str) -> dict:
    """Compte les pairs bruit (AST + symboles test_*) sans écrire."""
    try:
        cnt = run(
            """
            MATCH (a:Symbole {user_id: $u})-[r:PAIR]->(b:Symbole)
            WHERE r.rel IN $rels
               OR a.nom STARTS WITH 'test_' OR b.nom STARTS WITH 'test_'
               OR a.nom ENDS WITH '_test' OR b.nom ENDS WITH '_test'
            RETURN count(r) AS n
            """,
            u=user_id,
            rels=list(AST_PAIR_RELS),
        )
        rows = run(
            """
            MATCH (a:Symbole {user_id: $u})-[r:PAIR]->(b:Symbole)
            WHERE r.rel IN $rels
               OR a.nom STARTS WITH 'test_' OR b.nom STARTS WITH 'test_'
               OR a.nom ENDS WITH '_test' OR b.nom ENDS WITH '_test'
            RETURN r.rel AS rel, a.nom AS left_el, b.nom AS right_el
            LIMIT 8
            """,
            u=user_id,
            rels=list(AST_PAIR_RELS),
        )
        samples = [
            {"rel_name": r["rel"], "left_el": r["left_el"], "right_el": r["right_el"]}
            for r in rows
        ]
        return {
            "ok": True,
            "count": int((cnt[0]["n"] if cnt else 0) or 0),
            "samples": samples,
        }
    except Exception as e:
        return _fail(e)


def purge_noise_pairs(user_id: str, *, dry_run: bool = True) -> dict:
    """Supprime en bulk les pairs AST / test_* (dry_run = preview seulement)."""
    prev = preview_noise_pairs(user_id)
    if not prev.get("ok"):
        return prev
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "deleted": 0,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
        }
    try:
        rows = run(
            """
            MATCH (a:Symbole {user_id: $u})-[r:PAIR]->(b:Symbole)
            WHERE r.rel IN $rels
               OR a.nom STARTS WITH 'test_' OR b.nom STARTS WITH 'test_'
               OR a.nom ENDS WITH '_test' OR b.nom ENDS WITH '_test'
            WITH r
            DELETE r
            RETURN count(*) AS n
            """,
            u=user_id,
            rels=list(AST_PAIR_RELS),
        )
        deleted = int((rows[0]["n"] if rows else 0) or 0)
        return {
            "ok": True,
            "dry_run": False,
            "deleted": deleted,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
        }
    except Exception as e:
        return _fail(e)


def preview_orphan_symbols(user_id: str) -> dict:
    """Symboles sans aucune arête (après purge pairs typiquement)."""
    try:
        rows = run(
            """
            MATCH (s:Symbole {user_id: $u})
            WHERE NOT (s)--()
            RETURN s.nom AS nom
            LIMIT 5000
            """,
            u=user_id,
        )
        return {
            "ok": True,
            "count": len(rows),
            "samples": [r["nom"] for r in rows[:8]],
        }
    except Exception as e:
        return _fail(e)


def purge_orphan_symbols(user_id: str, *, dry_run: bool = True) -> dict:
    prev = preview_orphan_symbols(user_id)
    if not prev.get("ok"):
        return prev
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "deleted": 0,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
        }
    try:
        rows = run(
            """
            MATCH (s:Symbole {user_id: $u})
            WHERE NOT (s)--()
            WITH s
            DETACH DELETE s
            RETURN count(*) AS n
            """,
            u=user_id,
        )
        deleted = int((rows[0]["n"] if rows else 0) or 0)
        return {
            "ok": True,
            "dry_run": False,
            "deleted": deleted,
            "would_delete": prev["count"],
            "samples": prev.get("samples") or [],
        }
    except Exception as e:
        return _fail(e)


def nettoyer_user(user_id: str) -> dict:
    """Purge complète d'un user (benchmark/tests)."""
    try:
        run(
            """
            MATCH (s:Symbole {user_id: $u})
            DETACH DELETE s
            """,
            u=user_id,
        )
        for label in ("SetOp", "Decl", "Negatif", "Trigger", "ComposeUnion"):
            run(f"MATCH (n:{label} {{user_id: $u}}) DETACH DELETE n", u=user_id)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}
