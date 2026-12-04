"""Tools — catalogue + activation/désactivation (registry, dispatch, API)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from auth.tokens import issue_token
from core import dispatch
from main import app
from tools import registry

client = TestClient(app)
client.headers.update({"Authorization": f"Bearer {issue_token('moise', ttl_s=3600)}"})


def test_catalogue_complet_et_actifs_par_defaut(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TOOLS_STATE_FILE", str(tmp_path / "tools_state.json"))
    cat = client.get("/tools").json()["tools"]
    names = {t["name"] for t in cat}
    assert "web_search" in names and "recall_memory" in names
    assert len(names) == len(registry.TOOL_FUNCS)
    assert all(t["enabled"] for t in cat)
    assert all(isinstance(t["description"], str) and t["description"] for t in cat)


def test_patch_toggle_persiste(tmp_path: Path, monkeypatch):
    state_file = tmp_path / "tools_state.json"
    monkeypatch.setenv("TOOLS_STATE_FILE", str(state_file))
    r = client.patch("/tools/web_search", json={"enabled": False})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "tool": "web_search", "enabled": False}
    assert json.loads(state_file.read_text())["web_search"] is False
    cat = {t["name"]: t for t in client.get("/tools").json()["tools"]}
    assert cat["web_search"]["enabled"] is False

    r = client.patch("/tools/web_search", json={"enabled": True})
    assert r.json()["enabled"] is True


def test_patch_tool_inconnu_404(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TOOLS_STATE_FILE", str(tmp_path / "tools_state.json"))
    assert client.patch("/tools/inexistant", json={"enabled": False}).status_code == 404


def test_dispatch_refuse_tool_desactive(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dispatch, "is_enabled", lambda name: False)
    out = dispatch._run_tool("web_search", {"user_id": "moise", "query": "test"}, "q")
    assert not out["ok"]
    assert out["disabled"] is True
    assert "désactivé" in out["reply"]


def test_dispatch_laisse_passer_tool_actif(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dispatch, "is_enabled", lambda name: True)
    # tool inconnu → erreur normale de routage, pas le message « désactivé »
    out = dispatch._run_tool("aucun_tool", {}, "q")
    assert not out["ok"]
    assert "désactivé" not in (out.get("reply") or "")


def test_chaine_carte_tool_desactive(tmp_path: Path, monkeypatch):
    """recall_memory désactivé : l'étape de chaîne vers recall est ignorée."""
    monkeypatch.setattr(dispatch, "is_enabled", lambda name: name != "recall_memory")
    out = dispatch._run_chain(
        "create_memory",
        {"ok": True, "data": [{"content": "x"}]},
        {"user_id": "moise"},
    )
    assert out.get("ok") is True
    assert not [e for e in out.get("chain", []) if e["tool"] == "recall_memory"]


def test_etat_persiste_puis_defaut_actif(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TOOLS_STATE_FILE", str(tmp_path / "tools_state.json"))
    assert registry.is_enabled("web_search") is True  # défaut : activé
    registry.set_enabled("web_search", False)
    assert registry.is_enabled("web_search") is False
    registry.set_enabled("web_search", True)
    assert registry.is_enabled("web_search") is True
