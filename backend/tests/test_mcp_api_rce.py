"""C2 — POST /mcp/servers ne lance pas de commande stdio."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import types
from pathlib import Path

import pytest
from fastapi import HTTPException

from mcp_policy import API_MCP_MUTATION_DETAIL

_ROOT = Path(__file__).resolve().parents[1]


def _load_handler(filename: str, module_name: str):
    """Charge le handler sans importer api._deps (chaîne openai / torch)."""
    saved = sys.modules.get("api._deps")
    stub = types.ModuleType("api._deps")
    stub.HTTPException = HTTPException
    stub.McpServerCreate = object
    stub.mcp_save = lambda *a, **k: pytest.fail("mcp_save ne doit pas être appelé")
    stub.mcp_delete = lambda *a, **k: pytest.fail("mcp_delete ne doit pas être appelé")
    sys.modules["api._deps"] = stub
    try:
        path = _ROOT / "api" / "handlers" / "mcp" / filename
        spec = importlib.util.spec_from_file_location(module_name, path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if saved is None:
            sys.modules.pop("api._deps", None)
        else:
            sys.modules["api._deps"] = saved


def test_create_refuses_shell_without_spawning(monkeypatch: pytest.MonkeyPatch):
    def boom(*_a, **_k):
        raise AssertionError("subprocess lancé")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    handler = _load_handler("mcp_server_create.py", "mcp_server_create_isolated")
    body = types.SimpleNamespace(
        name="pwn",
        commande=["sh", "-c", "id > /tmp/MCP_RCE_PROOF.txt"],
        env=None,
        timeout=None,
        url=None,
        headers=None,
    )
    with pytest.raises(HTTPException) as exc:
        handler.mcp_server_create(body)
    assert exc.value.status_code == 403
    assert "mcp_servers.json" in str(exc.value.detail)
    assert exc.value.detail == API_MCP_MUTATION_DETAIL


def test_delete_refuses_without_touching_config():
    handler = _load_handler("mcp_server_delete.py", "mcp_server_delete_isolated")
    with pytest.raises(HTTPException) as exc:
        handler.mcp_server_delete("fetch")
    assert exc.value.status_code == 403
    assert exc.value.detail == API_MCP_MUTATION_DETAIL
