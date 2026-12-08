"""Index outils (natif+MCP) + workflows liés à des actions réelles."""

from __future__ import annotations

import time


def _stub_lifespan_side_effects(monkeypatch):
    """Évite schedulers / seeds lourds pour chronométrer le boot index seul."""
    import app.lifespan as lf

    for attr in (
        "perception_scheduler",
        "exploration_scheduler",
        "consolidation_scheduler",
    ):
        sched = getattr(lf, attr)
        monkeypatch.setattr(sched, "start", lambda: None)
        monkeypatch.setattr(sched, "stop", lambda: None)

    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setenv("CAUSAL_MANUAL_SEED", "0")
    monkeypatch.setenv("INTENT_GRAPH_SEED", "0")
    monkeypatch.setenv("WORKFLOW_GRAPH_SEED", "0")
    monkeypatch.setenv("DIGEST_SCHEDULER", "0")
    monkeypatch.setenv("DECIDE_SCHEDULER", "0")
    monkeypatch.setenv("SELF_IMPROVE_SCHEDULER", "0")
    monkeypatch.setenv("WEB_SEARCH_SEED_AUTO", "0")

    monkeypatch.setattr(
        "exploration.search_seed.bootstrap_auto",
        lambda: {"started": False},
        raising=False,
    )
    monkeypatch.setattr(
        "causality.graph_causal.seed_causal_taxonomy",
        lambda: {"ok": True, "written": 0},
        raising=False,
    )
    monkeypatch.setattr(
        "world.intent_graph.refresh_route_cache",
        lambda: {"ok": True, "size": 0},
        raising=False,
    )
    monkeypatch.setattr(
        "auth.users.bootstrap_users",
        lambda: {"created": False},
        raising=False,
    )
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    monkeypatch.setattr("app.startup_guard.check_startup_security", lambda: None)


def test_lifespan_non_bloquant(monkeypatch):
    """boot_tool_index lent → lifespan/TestClient entre en <1 s ; building→ready."""
    from fastapi.testclient import TestClient

    from world import tool_index as ti

    _stub_lifespan_side_effects(monkeypatch)

    def slow_boot(*_a, **_k):
        time.sleep(5)
        return {
            "ok": True,
            "index": {"n_native": 1, "n_mcp": 0, "n_total": 1},
        }

    monkeypatch.setattr(ti, "boot_tool_index", slow_boot)
    # I6 — état initial via monkeypatch, pas mutation globale persistante.
    monkeypatch.setattr(ti, "_BOOT_STATE", "ready")

    from app.factory import create_app

    t0 = time.perf_counter()
    with TestClient(create_app()) as client:
        entered = time.perf_counter() - t0
        assert entered < 1.0, f"lifespan bloqué {entered:.2f}s"
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["tool_index"] == "building"

        deadline = time.time() + 8
        state = "building"
        while time.time() < deadline:
            state = ti.get_boot_state()
            if state == "ready":
                break
            time.sleep(0.05)
        assert state == "ready"
        assert client.get("/health").json()["tool_index"] == "ready"
    # Attendre la fin du thread daemon de boot (I6).
    for th in __import__("threading").enumerate():
        if th.name == "sindia-tool-index-boot" and th.is_alive():
            th.join(timeout=8)


def test_boot_erreur_isolee(monkeypatch, capsys):
    """Exception dans le thread de boot : journalisée, API intacte."""
    from fastapi.testclient import TestClient

    from world import tool_index as ti

    _stub_lifespan_side_effects(monkeypatch)

    def boom(*_a, **_k):
        raise RuntimeError("boot index simulé en échec")

    monkeypatch.setattr(ti, "boot_tool_index", boom)
    monkeypatch.setattr(ti, "_BOOT_STATE", "ready")

    from app.factory import create_app

    with TestClient(create_app()) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        deadline = time.time() + 3
        state = ti.get_boot_state()
        while time.time() < deadline:
            state = ti.get_boot_state()
            if state == "error":
                break
            time.sleep(0.05)
        assert state == "error"
    for th in __import__("threading").enumerate():
        if th.name == "sindia-tool-index-boot" and th.is_alive():
            th.join(timeout=3)
        assert client.get("/health").json()["tool_index"] == "error"

    captured = capsys.readouterr()
    assert "boot index simulé en échec" in captured.out


def test_build_tool_index_includes_natives(tmp_path, monkeypatch):
    from world import tool_index as ti

    monkeypatch.setattr(ti, "INDEX_PATH", tmp_path / "tool_index.json")
    monkeypatch.setattr(ti, "CATALOG_PATH", tmp_path / "missing_mcp.json")
    # catalog vide
    idx = ti.build_tool_index("moise")
    assert idx["ok"] is True
    assert idx["n_native"] >= 10
    assert idx["n_standalone"] == idx["n_total"]
    ids = {t["id"] for t in idx["tools"]}
    assert "web_search" in ids
    assert "mcp_call" in ids


def test_build_tool_index_merges_mcp_catalog(tmp_path, monkeypatch):
    from world import tool_index as ti

    monkeypatch.setattr(ti, "INDEX_PATH", tmp_path / "tool_index.json")
    cat = tmp_path / "mcp_catalog.json"
    cat.write_text(
        """{
      "texer": {
        "tools": {
          "list_tasks": {
            "id": "mcp.texer.list_tasks",
            "description": "Lister tickets",
            "read_safe": true,
            "graph_el": "mcp_texer_list_tasks"
          },
          "create_task": {
            "id": "mcp.texer.create_task",
            "description": "Créer",
            "read_safe": false,
            "graph_el": "mcp_texer_create_task"
          }
        }
      }
    }"""
    )
    monkeypatch.setattr(ti, "CATALOG_PATH", cat)
    idx = ti.build_tool_index("moise")
    assert idx["n_mcp"] == 2
    mcp_ids = {t["id"] for t in idx["tools"] if t["kind"] == "mcp"}
    assert "mcp.texer.list_tasks" in mcp_ids
    solo = ti.list_standalone_tools("moise", kind="mcp", read_safe_only=True)
    assert all(t["read_safe"] for t in solo)
    assert any(t["id"] == "mcp.texer.list_tasks" for t in solo)


def test_resolve_callable_native_and_mcp():
    from world.tool_index import resolve_callable

    n = resolve_callable("web_search")
    assert n["ok"] and n["kind"] == "native"
    assert n["action"]["type"] == "tool"
    m = resolve_callable("mcp.texer.list_tasks")
    assert m["ok"] and m["kind"] == "mcp"
    assert m["action"]["type"] == "mcp_call"
    assert m["action"]["server"] == "texer"
    bad = resolve_callable("outil_fantome_xyz")
    assert bad["ok"] is False


def test_register_workflow_requires_real_action(tmp_path, monkeypatch):
    from world import workflow_graph as wg

    monkeypatch.setattr(wg, "STORE_PATH", tmp_path / "workflows.json")
    monkeypatch.setattr(wg, "WORKFLOW_GRAPH_SEED", False)

    bad = wg.register_workflow(
        "moise",
        name="vide",
        steps=[{"label": "rien"}],
        seed_graph=False,
    )
    assert bad["ok"] is False

    ok = wg.register_workflow(
        "moise",
        name="Recherche",
        steps=[
            {"tool_id": "web_search", "label": "Chercher"},
            {"tool_id": "recall_memory", "label": "Mémoire"},
        ],
        seed_graph=False,
        workflow_id="wf_test_research",
    )
    assert ok["ok"] is True
    steps = ok["workflow"]["steps"]
    assert steps[0]["action"]["type"] == "tool"
    assert steps[0]["action"]["name"] == "web_search"

    listed = wg.list_workflows("moise")
    assert any(w["id"] == "wf_test_research" for w in listed["workflows"])


def test_run_workflow_dry_run(tmp_path, monkeypatch):
    from world import workflow_graph as wg

    monkeypatch.setattr(wg, "STORE_PATH", tmp_path / "workflows.json")
    monkeypatch.setattr(wg, "WORKFLOW_GRAPH_SEED", False)
    wg.register_workflow(
        "moise",
        name="Solo mail",
        steps=[{"tool_id": "mail_list", "label": "Mails"}],
        seed_graph=False,
        workflow_id="wf_mail",
    )
    out = wg.run_workflow("moise", "wf_mail", dry_run=True)
    assert out["ok"] is True
    assert out["results"][0]["dry_run"] is True


def test_explore_includes_mcp_standalone(tmp_path, monkeypatch):
    from world import tool_index as ti
    from world import workflow_graph as wg

    monkeypatch.setattr(wg, "STORE_PATH", tmp_path / "workflows.json")
    monkeypatch.setattr(wg, "WORKFLOW_GRAPH_SEED", False)
    monkeypatch.setattr(ti, "INDEX_PATH", tmp_path / "tool_index.json")
    cat = tmp_path / "mcp_catalog.json"
    cat.write_text(
        """{
      "texer": {
        "tools": {
          "list_tasks": {
            "id": "mcp.texer.list_tasks",
            "description": "Lister tickets",
            "read_safe": true,
            "graph_el": "mcp_texer_list_tasks"
          }
        }
      }
    }"""
    )
    monkeypatch.setattr(ti, "CATALOG_PATH", cat)

    out = wg.explore_workflows("moise", register=True, limit=10)
    assert out["ok"] is True
    assert out["n_mcp"] >= 1
    sources = {p["source"] for p in out["proposals"]}
    assert "mcp_standalone" in sources or "template" in sources
    assert any(
        "mcp.texer.list_tasks" in (p.get("tools") or []) for p in out["proposals"]
    )
    assert out["registered"]


def test_assert_tool_trigger_accepts_mcp(monkeypatch):
    from tools import inference_tools as it

    calls = []

    def fake_add(uid, cond, tool):
        calls.append((cond, tool))
        return {"ok": True}

    monkeypatch.setattr(it, "add_tool_trigger", fake_add)
    out = it.assert_tool_trigger("moise", "tickets", "mcp.texer.list_tasks")
    assert out["ok"] is True
    assert calls[-1] == ("tickets", "mcp.texer.list_tasks")

    bad = it.assert_tool_trigger("moise", "x", "outil_inconnu_zzz")
    assert bad["ok"] is False
