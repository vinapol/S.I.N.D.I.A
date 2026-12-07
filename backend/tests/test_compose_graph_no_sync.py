"""P6b — plus de glue_code / hypothesis vers Neo4j ; purge dry-run sûre."""

from __future__ import annotations

from world import compose_graph as cg
from scripts import purge_code_compose_recipes as purge


def test_sync_recipes_does_not_pass_glue_or_hypothesis(monkeypatch):
    calls: list[dict] = []

    def fake_learn(user_id, **kwargs):
        calls.append(dict(kwargs))
        return {"ok": True, "rule": {"left_el": "a", "right_el": "b", "result": "c"}}

    class _Conn:
        def execute(self, sql, params=None):
            assert "glue_code" not in sql
            assert "hypothesis" not in sql

            class _R:
                def fetchall(self_inner):
                    return [
                        {
                            "id": "r1",
                            "snippet_a": "s1",
                            "snippet_b": "s2",
                            "langage": "python",
                            "occurrences": 1,
                        }
                    ]

            return _R()

        def close(self):
            return None

    monkeypatch.setattr(cg, "seed_syntax_alphabet", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(cg, "learn_recipe", fake_learn)
    monkeypatch.setattr(cg, "list_compose", lambda *a, **k: [])
    monkeypatch.setattr("db.get_connection", lambda: _Conn())
    monkeypatch.setattr(
        "exploration.snippet_store.list_snippets",
        lambda **kw: {
            "snippets": [
                {"id": "s1", "code": "def a():\n    return 1\n"},
                {"id": "s2", "code": "for i in range(2):\n    print(i)\n"},
            ]
        },
    )

    out = cg.sync_recipes_to_graph("u", limit=10)
    assert out["ok"] is True
    assert out["synced"] == 1
    assert calls
    assert calls[0].get("glue") == ""
    assert calls[0].get("hypothesis") == ""
    assert "glue_code" not in calls[0]
    assert calls[0].get("recipe_id") == "r1"


def test_purge_script_dry_run_does_not_mutate(monkeypatch):
    ran: list[str] = []

    def fake_run(cypher, **params):
        ran.append(cypher)
        if "RETURN un.user_id" in cypher or "RETURN un.a" in cypher:
            return [
                {
                    "user_id": "u",
                    "left_el": "def_fn",
                    "right_el": "for_loop",
                    "result": "composition",
                    "recipe_id": "r1",
                    "source": "learn:compose",
                    "poids": 1.15,
                }
            ]
        # Un DELETE en dry-run ne doit pas être appelé
        raise AssertionError(f"mutation inattendue: {cypher[:80]}")

    monkeypatch.setattr("graph.neo4j_store.run", fake_run)

    prev = purge.preview_compose_recipe_sync("u")
    assert prev["ok"] and prev["count"] == 1
    assert purge.COMPOSE_UNION_LABEL in prev["labels"]["nodes"]
    assert purge.IMPLIES_REL in prev["labels"]["relationships"]

    result = purge.purge_compose_recipe_sync("u", dry_run=True)
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["deleted_implies"] == 0
    assert result["would_delete"] == 1
    assert all("DELETE" not in c for c in ran)


def test_purge_apply_deletes_implies(monkeypatch):
    calls: list[str] = []

    def fake_run(cypher, **params):
        calls.append(cypher)
        if "DELETE r" in cypher:
            return [{"n": 2}]
        if "DETACH DELETE" in cypher:
            return [{"n": 1}]
        return [
            {
                "user_id": "u",
                "left_el": "a",
                "right_el": "b",
                "result": "c",
                "recipe_id": "r",
                "source": "learn:compose",
                "poids": 1.0,
            },
            {
                "user_id": "u",
                "left_el": "a",
                "right_el": "b",
                "result": "d",
                "recipe_id": "r2",
                "source": "learn:compose",
                "poids": 1.0,
            },
        ]

    monkeypatch.setattr("graph.neo4j_store.run", fake_run)
    result = purge.purge_compose_recipe_sync("u", dry_run=False)
    assert result["ok"] and result["dry_run"] is False
    assert result["deleted_implies"] == 2
    assert result["deleted_unions"] == 1
    assert any("DELETE r" in c for c in calls)
