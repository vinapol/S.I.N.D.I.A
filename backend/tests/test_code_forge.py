"""Plans de code + demandes d'outils (sans hot-reload)."""

from __future__ import annotations

from input.parse_guard import fast_path
from world import code_forge as cf
from world.plan import _code_steps, detect_scenario


def test_fast_path_code_forge():
    hit = fast_path("crée un outil echo_ping qui renvoie le texte")
    assert hit and hit[0] == "CODE_FORGE"
    hit2 = fast_path("fais un plan de code pour parser les factures")
    assert hit2 and hit2[0] == "CODE_FORGE"


def test_detect_code_scenario_for_tool():
    assert detect_scenario("créer un outil parse_invoice") == "code"


def test_code_steps_forge():
    steps = _code_steps("Plan de code et créer l'outil hello_world — echo")
    types = [((s.get("action") or {}).get("type")) for s in steps]
    assert "code_plan_write" in types
    assert "scaffold_tool" in types


def test_write_and_scaffold_creates_tool_request(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "_PLANS_DIR", tmp_path / "plans")

    plan = cf.write_code_plan(
        "moise",
        goal="outil hello_echo qui renvoie le query",
        name="hello_echo",
        purpose="echo query",
    )
    assert plan["ok"] is True
    assert list((tmp_path / "plans").glob("*.md"))
    body = next((tmp_path / "plans").glob("*.md")).read_text(encoding="utf-8")
    assert "hot-reload" in body.casefold() or "tool_request" in body.casefold()

    captured: dict = {}

    def fake_propose(user_id, **kwargs):
        captured["user_id"] = user_id
        captured.update(kwargs)
        return {
            "ok": True,
            "data": {"name_slug": "hello_echo", "statut": "pending"},
            "reply": "Demande en file",
        }

    monkeypatch.setattr("world.tool_request.propose_request", fake_propose)
    out = cf.scaffold_user_tool(
        "moise",
        name="hello_echo",
        purpose="echo query",
    )
    assert out["ok"] is True
    assert out["tool"] == "hello_echo"
    assert captured.get("name_hint") == "hello_echo"
    assert captured.get("source") == "code_forge"
    # Pas d'écriture sous tools/user/
    user_dir = tmp_path / "user"
    assert not (user_dir / "hello_echo.py").exists()


def test_reload_user_tools_disabled():
    out = cf.reload_user_tools()
    assert out["ok"] is False
    assert out.get("disabled") is True
    assert out.get("n") == 0


def test_propose_code_forge_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "_PLANS_DIR", tmp_path / "plans")

    def fake_propose(user_id, **kwargs):
        return {
            "ok": True,
            "data": {"name_slug": kwargs.get("name_hint"), "statut": "pending"},
            "reply": "ok",
        }

    monkeypatch.setattr("world.tool_request.propose_request", fake_propose)
    out = cf.propose_code_forge_plan(
        "moise",
        goal="crée un outil ping_status qui renvoie pong",
        with_scaffold=True,
    )
    assert out["ok"] is True
    assert out["tool"]
    assert out["plan"]["ok"] is True
    assert out["tool_request"]["ok"] is True
