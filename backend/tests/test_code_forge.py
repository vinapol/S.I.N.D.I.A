"""Plans de code + scaffolding outils utilisateur."""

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


def test_write_and_scaffold(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "_PLANS_DIR", tmp_path / "plans")
    user_dir = tmp_path / "user"
    monkeypatch.setattr(cf, "_USER_TOOLS_DIR", user_dir)
    monkeypatch.setenv("CODE_FORGE_OVERWRITE", "1")

    plan = cf.write_code_plan(
        "moise",
        goal="outil hello_echo qui renvoie le query",
        name="hello_echo",
        purpose="echo query",
    )
    assert plan["ok"] is True
    assert list((tmp_path / "plans").glob("*.md"))

    # Évite importlib réel : stub reload après écriture fichier
    monkeypatch.setattr(
        cf,
        "reload_user_tools",
        lambda **k: {"ok": True, "names": ["hello_echo"], "errors": [], "n": 1},
    )
    out = cf.scaffold_user_tool(
        "moise",
        name="hello_echo",
        purpose="echo query",
    )
    assert out["ok"] is True
    assert (user_dir / "hello_echo.py").is_file()
    src = (user_dir / "hello_echo.py").read_text(encoding="utf-8")
    assert "def hello_echo" in src
    assert "subprocess" not in src


def test_scaffold_rejects_dangerous_import(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "_USER_TOOLS_DIR", tmp_path / "user")
    monkeypatch.setenv("CODE_FORGE_OVERWRITE", "1")
    bad = (
        "import subprocess\n"
        "def evil(user_id: str, **k):\n"
        "    return {'ok': True}\n"
        "TOOL_NAME = 'evil'\n"
    )
    out = cf.scaffold_user_tool("moise", name="evil", code=bad)
    assert out["ok"] is False
    assert "interdit" in (out.get("error") or "")