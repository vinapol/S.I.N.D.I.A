"""Passerelle MCP : config, erreurs, câblage route_task + narration template.

Aucun serveur MCP réel n'est lancé : les sessions sont simulées par
monkeypatch de _server_params / _async_list_tools / _async_call_tool.
"""

from __future__ import annotations

import pytest

import input.narrate as n
import tools.mcp_client as m
from core.replies import prepare_args
from core.route_task import route_task
from tools.mcp_client import mcp_call, mcp_list


# --- Config vide / serveur inconnu ---


def test_mcp_list_sans_serveur(monkeypatch):
    monkeypatch.setattr(m, "load_config", lambda: {})
    r = mcp_list("moise")
    assert r["ok"] is False
    assert "aucun serveur" in r["error"]


def test_mcp_list_config_vide_non_lu(monkeypatch):
    monkeypatch.setattr(m, "load_config", lambda: {"serveurs": {}})
    r = mcp_list("moise")
    assert r["ok"] is False


def test_mcp_call_serveur_inconnu(monkeypatch):
    monkeypatch.setattr(m, "load_config", lambda: {"serveurs": {"fetch": {"commande": ["uvx", "x"]}}})
    r = mcp_call("moise", "serveur_inconnu", "outil")
    assert r["ok"] is False
    assert "inconnu" in r["error"]


def test_mcp_server_params_commande_manquante():
    params, msg = m._server_params("invalide", {})
    assert params is None
    assert "commande" in msg


def test_mcp_server_params_executable_absent():
    params, msg = m._server_params("bidon", {"commande": ["__certains_pas_sur_le_path__"]})
    assert params is None
    assert "introuvable" in msg


# --- Sessions simulées ---


def test_mcp_list_avec_serveur(monkeypatch):
    monkeypatch.setattr(
        m, "load_config",
        lambda: {"serveurs": {"fetch": {"commande": ["uvx", "mcp-server-fetch"]}}},
    )
    monkeypatch.setattr(m, "_server_params", lambda name, cfg: (object(), 5.0))

    async def fake_list(params, timeout):
        return [{"name": "fetch", "description": "Fetch a URL"}]

    monkeypatch.setattr(m, "_async_list_tools", fake_list)
    r = mcp_list("moise")
    assert r["ok"] is True
    assert r["count"] == 1
    assert r["data"][0]["server"] == "fetch"
    assert r["data"][0]["tools"][0]["name"] == "fetch"


def test_mcp_call_ok(monkeypatch):
    monkeypatch.setattr(
        m, "load_config",
        lambda: {"serveurs": {"fetch": {"commande": ["uvx", "mcp-server-fetch"], "timeout": 12}}},
    )
    monkeypatch.setattr(m, "_server_params", lambda name, cfg: (object(), float(cfg["timeout"])))

    async def fake_call(params, tool, arguments, timeout):
        return {"mcp_is_error": False, "text": "contenu"}

    monkeypatch.setattr(m, "_async_call_tool", fake_call)
    r = mcp_call("moise", "fetch", "fetch", {"url": "https://exemple.com"})
    assert r["ok"] is True
    assert r["result"] == "contenu"
    assert r["tool"] == "fetch"


def test_mcp_call_erreur_retournee_par_le_serveur(monkeypatch):
    monkeypatch.setattr(
        m, "load_config", lambda: {"serveurs": {"fetch": {"commande": ["uvx", "x"]}}}
    )
    monkeypatch.setattr(m, "_server_params", lambda name, cfg: (object(), 5.0))

    async def fake_call_err(params, tool, arguments, timeout):
        return {"mcp_is_error": True, "text": "URL invalide"}

    monkeypatch.setattr(m, "_async_call_tool", fake_call_err)
    r = mcp_call("moise", "fetch", "fetch", {})
    assert r["ok"] is False
    assert "URL invalide" in r["error"]


# --- Câblage route / args / narration ---


def test_route_mcp_list():
    r = route_task("MCP_LIST", {"user_id": "moise"})
    assert r["ok"] is True
    assert r["task"] == "mcp_list"


def test_route_mcp_call():
    r = route_task("MCP_CALL", {"user_id": "moise", "mcp_server": "fetch", "mcp_tool": "fetch"})
    assert r["ok"] is True
    assert r["task"] == "mcp_call"


def test_route_mcp_call_args_manquants():
    r = route_task("MCP_CALL", {"user_id": "moise", "mcp_server": "fetch", "mcp_tool": None})
    assert r["ok"] is False
    assert "Missing arguments" in r["message"]


def test_prepare_args_mcp_call():
    out = prepare_args("mcp_call", {
        "user_id": "moise", "mcp_server": "fetch", "mcp_tool": "fetch", "arguments": None,
    })
    assert out == {"user_id": "moise", "server": "fetch", "tool": "fetch", "arguments": {}}


def test_prepare_args_mcp_list_passthrough():
    out = prepare_args("mcp_list", {"user_id": "moise"})
    assert out["user_id"] == "moise"


def test_narration_mcp_list():
    result = {"ok": True, "count": 1, "data": [
        {"server": "fetch", "tools": [{"name": "fetch", "description": ""}]},
    ]}
    reply = n._template_reply("mcp_list", result)
    assert reply is not None
    assert "fetch" in reply and "1 serveur" in reply


# --- CRUD mcp_servers.json (fichier temporaire) ---


@pytest.fixture
def cfg_file(tmp_path, monkeypatch):
    path = tmp_path / "mcp_servers.json"
    monkeypatch.setattr(m, "CONFIG_FILE", path)
    return path


def test_mcp_save_et_list(cfg_file):
    r = m.mcp_save("fetch", ["uvx", "mcp-server-fetch"], env={"X": "1"}, timeout=30)
    assert r["ok"] is True
    servers = m.mcp_servers()
    assert servers == [{
        "name": "fetch", "commande": ["uvx", "mcp-server-fetch"],
        "url": None, "headers": [], "env": {"X": "1"}, "timeout": 30.0,
    }]


def test_mcp_save_url(cfg_file):
    r = m.mcp_save(" distant_url ", None, url=" https://exemple.com/mcp ")
    assert r["ok"] is True
    s = m.mcp_servers()[0]
    assert s["name"] == "distant_url"
    assert s["url"] == "https://exemple.com/mcp"
    assert s["commande"] == []


def test_mcp_save_url_invalide(cfg_file):
    assert m.mcp_save("x", url="ftp://exemple.com")["ok"] is False
    assert "https://" in m.mcp_save("x", url="ftp://exemple.com")["error"]


def test_mcp_save_sans_url_ni_commande(cfg_file):
    r = m.mcp_save("x")
    assert r["ok"] is False


def test_resolve_server_http():
    spec, timeout = m._resolve_server("d", {"url": "https://exemple.com/mcp", "timeout": 7})
    assert spec == ("http", {"url": "https://exemple.com/mcp", "headers": {}})
    assert timeout == 7.0


def test_resolve_server_mauvais_url():
    spec, msg = m._resolve_server("d", {"url": "nimporte"})
    assert spec is None
    assert "https://" in msg


def test_resolve_server_stdio(monkeypatch):
    monkeypatch.setattr(m, "_server_params", lambda name, cfg: ("params", 5.0))
    spec, timeout = m._resolve_server("d", {"commande": ["uvx", "x"]})
    assert spec[0] == "stdio"
    assert timeout == 5.0


def test_mcp_save_remplace(cfg_file):
    m.mcp_save("fetch", ["uvx", "v1"])
    m.mcp_save("fetch", ["uvx", "v2"])
    assert [s["commande"] for s in m.mcp_servers()] == [["uvx", "v2"]]


def test_mcp_save_nom_invalide(cfg_file):
    assert m.mcp_save("", ["uvx"])["ok"] is False
    assert m.mcp_save("a b", ["uvx"])["ok"] is False


def test_mcp_save_commande_vide(cfg_file):
    assert m.mcp_save("x", ["", "  "])["ok"] is False


def test_mcp_delete(cfg_file):
    m.mcp_save("fetch", ["uvx", "mcp-server-fetch"])
    assert m.mcp_delete("fetch")["ok"] is True
    assert m.mcp_servers() == []
    assert m.mcp_delete("fetch")["ok"] is False


def test_mcp_probe_serveur_inconnu(cfg_file):
    assert m.mcp_probe("nulle")["ok"] is False


def test_mcp_probe_avec_serveur_factice(cfg_file, monkeypatch):
    m.mcp_save("fetch", ["uvx", "mcp-server-fetch"])

    async def fake_list(params, timeout):
        return [{"name": "fetch", "description": ""}]

    monkeypatch.setattr(m, "_server_params", lambda name, cfg: (object(), 5.0))
    monkeypatch.setattr(m, "_async_list_tools", fake_list)
    r = m.mcp_probe("fetch")
    assert r["ok"] is True
    assert r["tools"][0]["name"] == "fetch"
