"""#64 leftover — code_edit ne synchronise pas le texte LLM vers Neo4j."""

from __future__ import annotations

from pathlib import Path

import session.code_edit as ce


def test_apply_pending_learn_recipe_empty_glue(monkeypatch, tmp_path):
    captured: dict = {}

    def fake_learn(user_id, ok=True, glue="x", hypothesis="y", **kwargs):
        captured["glue"] = glue
        captured["hypothesis"] = hypothesis
        captured["ok"] = ok
        return {"ok": True}

    root = tmp_path
    rel = "tools/user/x.py"
    (root / "tools" / "user").mkdir(parents=True)
    monkeypatch.setattr(
        ce,
        "_PENDING",
        {
            "u1": {
                "root_path": str(root),
                "path": rel,
                "new_content": "SECRET_LLM_CODE = 1\n",
                "message": "inject me into neo4j",
                "project_id": None,
            }
        },
    )
    monkeypatch.setattr(
        ce,
        "_confine",
        lambda uid, root_p, path: (root / path, None),
    )
    monkeypatch.setattr(
        "tools.file_ops.write_checked",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "world.compose_graph.learn_recipe",
        fake_learn,
    )
    monkeypatch.setattr(
        "world.code_learn.learn_from_context",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "world.loop_learn.record_outcome",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "world.graph_feed.feed_from_code_apply",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "session.projects.get_active_project",
        lambda *a, **k: {},
    )

    out = ce.apply_pending("u1")
    assert out["ok"] is True
    assert captured.get("glue") == ""
    assert captured.get("hypothesis") == ""
    assert captured.get("ok") is True


def test_code_edit_source_has_empty_glue():
    src = Path(ce.__file__).read_text(encoding="utf-8")
    assert 'glue=""' in src
    assert 'hypothesis=""' in src
    assert 'glue=str(prop.get("new_content")' not in src
    assert 'hypothesis=str(prop.get("message")' not in src
