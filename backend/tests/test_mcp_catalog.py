"""Indexation MCP → graphe d'outils + triggers."""

from __future__ import annotations

from core.tool_triggers import auto_args_for, is_auto_safe_tool
from world import mcp_catalog as cat


def test_mcp_tool_id_roundtrip():
    tid = cat.mcp_tool_id("texer", "list_tasks")
    assert tid == "mcp.texer.list_tasks"
    assert cat.parse_mcp_tool_id(tid) == ("texer", "list_tasks")


def test_read_safe_heuristic():
    assert cat.is_read_safe("list_tasks")
    assert cat.is_read_safe("get_workload")
    assert not cat.is_read_safe("create_task")
    assert not cat.is_read_safe("delete_task")
    assert not cat.is_read_safe("batch_update_tasks")


def test_keywords_include_fr_aliases():
    k = cat._keywords("list_tasks", "Lister les tickets assignés")
    assert "task" in k or "ticket" in k or "tache" in k


def test_index_without_probe(monkeypatch, tmp_path):
    monkeypatch.setattr(cat, "CATALOG_PATH", tmp_path / "catalog.json")
    monkeypatch.setattr(cat, "_ensure_taxonomy", lambda uid: None)

    calls = {"inst": [], "pair": [], "trig": []}

    def fake_inst(uid, el, set_name):
        calls["inst"].append((el, set_name))
        return {"ok": True}

    def fake_pair(uid, rel, left, right):
        calls["pair"].append((rel, left, right))
        return {"ok": True}

    monkeypatch.setattr(
        "tools.inference_tools.assert_instance", fake_inst, raising=False
    )
    monkeypatch.setattr("tools.inference_tools.assert_pair", fake_pair, raising=False)

    # Patch where used inside index_mcp_server
    import tools.inference_tools as it

    monkeypatch.setattr(it, "assert_instance", fake_inst)
    monkeypatch.setattr(it, "assert_pair", fake_pair)

    def fake_trig(uid, cond, tool):
        calls["trig"].append((cond, tool))
        return {"ok": True}

    monkeypatch.setattr(cat, "add_tool_trigger", fake_trig)

    tools = [
        {"name": "list_tasks", "description": "Lister tickets"},
        {"name": "create_task", "description": "Créer ticket"},
        {"name": "get_workload", "description": "Charge WIP"},
    ]
    out = cat.index_mcp_server("texer", user_id="moise", tools=tools, probe=False)
    assert out["ok"] is True
    assert out["n_tools"] == 3
    assert out["n_read_safe"] == 2
    assert any(t == "mcp.texer.list_tasks" for _, t in calls["trig"])
    assert not any("create_task" in t for _, t in calls["trig"])
    assert is_auto_safe_tool("mcp.texer.list_tasks")
    args = auto_args_for("mcp.texer.list_tasks", "mes tickets")
    assert args and args["server"] == "texer" and args["tool"] == "list_tasks"


def test_mcp_save_indexes(monkeypatch, tmp_path):
    from tools import mcp_client as mc

    monkeypatch.setattr(mc, "CONFIG_FILE", tmp_path / "mcp.json")
    monkeypatch.setattr(mc, "_write_config", lambda cfg: (tmp_path / "mcp.json").write_text("{}"))
    monkeypatch.setattr(mc, "load_config", lambda: {"serveurs": {}})

    indexed = {}

    def fake_index(name, **kw):
        indexed["name"] = name
        return {"ok": True, "n_tools": 2}

    monkeypatch.setattr("world.mcp_catalog.index_mcp_server", fake_index)
    out = mc.mcp_save("texer", url="https://exemple.com/mcp", headers={"Authorization": "Bearer x"})
    assert out["ok"] is True
    assert indexed.get("name") == "texer"
    assert out.get("catalog", {}).get("ok") is True
