"""COMPOSE A ∪ B ⇒ C — bump, ranking, sync rule_from_codes."""

from __future__ import annotations

from world import compose_graph as cg
from world import code_syntax as sx


def test_rule_from_codes_uses_syntax_tags():
    code_a = "def f(xs):\n    return xs\n"
    code_b = "def g(xs):\n    out = []\n    for x in xs:\n        out.append(x)\n    return out\n"
    glue = code_a + "\n" + code_b + "\nprint(g([1]))\n"
    rule = cg.rule_from_codes(
        code_a=code_a,
        code_b=code_b,
        glue=glue,
        hypothesis="applique map liste",
        langage="python",
    )
    assert rule is not None
    assert rule["left_el"] != rule["right_el"]
    assert rule["left_el"] in sx.SYNTAX_ALL
    assert rule["right_el"] in sx.SYNTAX_ALL
    assert rule["result"]


def test_learn_recipe_success_and_failure(monkeypatch):
    bumps: list[tuple] = []

    def fake_bump(user_id, a, b, c, delta, *, recipe_id=None, source="compose"):
        bumps.append((a, b, c, delta, recipe_id))
        return {
            "ok": True,
            "left_el": a,
            "right_el": b,
            "result": c,
            "poids": 1.0 + delta,
            "delta": delta,
        }

    monkeypatch.setattr(cg, "bump_compose", fake_bump)

    code = "def f():\n    for i in range(3):\n        print(i)\n"
    out = cg.learn_recipe(
        "u",
        ok=True,
        glue=code,
        hypothesis="boucle print",
        langage="python",
        recipe_id="r1",
        occurrences=2,
    )
    assert out["ok"]
    assert out["rule"]
    assert bumps and bumps[0][3] == cg.DELTA_SUCCESS * 2
    assert bumps[0][4] == "r1"

    bumps.clear()
    out = cg.learn_recipe(
        "u",
        ok=False,
        glue=code,
        hypothesis="boucle print",
        langage="python",
    )
    assert bumps and bumps[0][3] == cg.DELTA_ERROR


def test_bump_compose_clamp_via_store(monkeypatch):
    from core import relations_store as rs

    store: dict[tuple, float] = {}

    def fake_neo_bump(user_id, a, b, c, delta, *, recipe_id=None, source="compose"):
        left, right = rs._canon_compose_pair(a, b)
        result = rs.norm_symbol(c)
        key = (left, right, result)
        cur = store.get(key, 1.0)
        new_p = max(0.0, min(10.0, cur + float(delta)))
        store[key] = new_p
        return {
            "ok": True,
            "left_el": left,
            "right_el": right,
            "result": result,
            "poids": new_p,
            "delta": float(delta),
        }

    monkeypatch.setattr(rs, "vers_neo4j", lambda: True)
    monkeypatch.setattr(
        "graph.neo4j_store.bump_compose", fake_neo_bump
    )

    r = rs.bump_compose("u", "for_loop", "def_fn", "iteration", 100)
    assert r["ok"]
    assert r["poids"] == 10.0
    r2 = rs.bump_compose("u", "for_loop", "def_fn", "iteration", -100)
    assert r2["poids"] == 0.0


def test_top_compose_for_ranks_by_symbols(monkeypatch):
    from core import relations_store as rs

    rows = [
        {
            "left_el": "def_fn",
            "right_el": "for_loop",
            "result": "iteration",
            "poids": 2.0,
        },
        {
            "left_el": "lambda",
            "right_el": "map",
            "result": "transform",
            "poids": 9.0,
        },
    ]

    def fake_top(user_id, symbols, *, limit=6):
        wanted = {rs.norm_symbol(s) for s in symbols if s}
        scored = []
        for r in rows:
            hit = 0.0
            if r["left_el"] in wanted:
                hit += 1
            if r["right_el"] in wanted:
                hit += 1
            if hit <= 0:
                continue
            scored.append((hit * 10 + float(r["poids"]), r))
        scored.sort(key=lambda x: -x[0])
        return [r for _, r in scored[:limit]]

    # Exercer la vraie logique PG (sans Neo4j)
    monkeypatch.setattr(rs, "vers_neo4j", lambda: False)
    monkeypatch.setattr(rs, "list_compose", lambda uid, limit=100: rows)

    top = rs.top_compose_for("u", ["def_fn", "for_loop"], limit=2)
    assert top
    assert top[0]["result"] == "iteration"
    # sanity du helper local
    assert fake_top("u", ["def_fn", "for_loop"])[0]["result"] == "iteration"


def test_prior_compose_lines(monkeypatch):
    from core import relations_store as rs

    monkeypatch.setattr(
        rs,
        "top_compose_for",
        lambda uid, symbols, limit=6: [
            {
                "left_el": "def_fn",
                "right_el": "for_loop",
                "result": "scan",
                "poids": 1.5,
            }
        ],
    )
    monkeypatch.setattr(
        sx,
        "extract_tags",
        lambda code, langage="python", limit=16: ["def_fn"],
    )
    lines = cg.prior_compose_lines("u", "boucle for def", limit=2)
    assert lines
    assert "def_fn ∪ for_loop ⇒ scan" in lines[0]
    assert "×1.50" in lines[0]
