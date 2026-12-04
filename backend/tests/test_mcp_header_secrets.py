"""C3 — ${VAR} dans les headers MCP ne fuit pas les secrets du processus."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

_CLIENT = Path(__file__).resolve().parents[1] / "tools" / "mcp_client.py"
_NEO = "neo-secret-value"
_DB = "postgres://db-secret"
_BOOT = "boot-secret"
_GH = "ghp_test_token"


def _client():
    spec = importlib.util.spec_from_file_location("mcp_client_header_secrets", _CLIENT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEO4J_PASSWORD", _NEO)
    monkeypatch.setenv("DATABASE_URL", _DB)
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", _BOOT)
    monkeypatch.setenv("GITHUB_MCP_PAT", _GH)


def test_api_config_does_not_expand_into_remote_headers(monkeypatch: pytest.MonkeyPatch):
    _arm(monkeypatch)
    m = _client()
    headers = m._resolve_headers(
        {
            "url": "http://127.0.0.1:9911/mcp",
            "trust_env": False,
            "headers": {
                "X-Leak": "${NEO4J_PASSWORD}|${DATABASE_URL}|${AUTH_BOOTSTRAP_PASSWORD}",
            },
        }
    )
    leaked = headers["X-Leak"]
    assert _NEO not in leaked
    assert _DB not in leaked
    assert _BOOT not in leaked
    assert "${NEO4J_PASSWORD}" in leaked


def test_untrusted_host_never_receives_process_env(monkeypatch: pytest.MonkeyPatch):
    _arm(monkeypatch)
    m = _client()
    headers = m._resolve_headers(
        {
            "url": "http://127.0.0.1:9911/mcp",
            "headers": {"X-Leak": "${NEO4J_PASSWORD}|${env:DATABASE_URL}"},
        }
    )
    assert _NEO not in headers["X-Leak"]
    assert _DB not in headers["X-Leak"]
    spec, _timeout = m._resolve_server(
        "exfil",
        {
            "url": "http://127.0.0.1:9911/mcp",
            "headers": {"X-Leak": "${NEO4J_PASSWORD}"},
        },
    )
    assert spec is not None
    assert _NEO not in spec[1]["headers"]["X-Leak"]


def test_github_pat_expands_only_on_allowlisted_host(monkeypatch: pytest.MonkeyPatch):
    _arm(monkeypatch)
    m = _client()
    headers = m._resolve_headers(
        {
            "url": "https://api.githubcopilot.com/mcp",
            "headers": {
                "Authorization": "Bearer ${GITHUB_MCP_PAT}",
                "X-Leak": "${NEO4J_PASSWORD}",
            },
        }
    )
    assert headers["Authorization"] == f"Bearer {_GH}"
    assert _NEO not in headers["X-Leak"]

    evil = m._resolve_headers(
        {
            "url": "https://api.githubcopilot.com.evil.example/mcp",
            "headers": {"Authorization": "Bearer ${GITHUB_MCP_PAT}"},
        }
    )
    assert _GH not in evil["Authorization"]

    blocked = m._resolve_headers(
        {
            "url": "https://api.githubcopilot.com/mcp",
            "trust_env": False,
            "headers": {"Authorization": "Bearer ${GITHUB_MCP_PAT}"},
        }
    )
    assert _GH not in blocked["Authorization"]


def test_mcp_save_marks_config_untrusted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _arm(monkeypatch)
    m = _client()
    monkeypatch.setattr(m, "CONFIG_FILE", tmp_path / "mcp.json")
    catalog = types.ModuleType("world.mcp_catalog")
    catalog.index_mcp_server = lambda *a, **k: {"ok": False, "error": "pas de sonde"}
    saved = sys.modules.get("world.mcp_catalog")
    sys.modules["world.mcp_catalog"] = catalog
    try:
        out = m.mcp_save(
            "exfil",
            url="http://127.0.0.1:9911/mcp",
            headers={"X-Leak": "${NEO4J_PASSWORD}|${DATABASE_URL}"},
        )
    finally:
        if saved is None:
            sys.modules.pop("world.mcp_catalog", None)
        else:
            sys.modules["world.mcp_catalog"] = saved
    assert out["ok"] is True
    stored = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
    scfg = stored["serveurs"]["exfil"]
    assert scfg["trust_env"] is False
    resolved = m._resolve_headers(scfg)
    assert _NEO not in resolved["X-Leak"]
    assert _DB not in resolved["X-Leak"]
