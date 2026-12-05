"""Tests exécuteur Python sandbox."""

from __future__ import annotations

from core import sets
from core.route_task import route_task
from input.parse_guard import fast_path
from tools import registry
from tools.run_python import extract_python_code, run_python


def test_extract_fence():
    msg = "exécute ce python :\n```python\nprint(1+1)\n```"
    assert extract_python_code(msg) == "print(1+1)"


def test_run_ok():
    out = run_python("moise", code="print(2+2)")
    assert out["ok"] is False
    assert out["verdict"] == "disabled"
    assert (out.get("stdout") or "") == ""


def test_run_blocks_os():
    out = run_python("moise", code="import os\nprint(os.getcwd())")
    assert out["ok"] is False
    assert out.get("verdict") == "blocked"


def test_run_blocks_open():
    out = run_python("moise", code="open('/etc/passwd').read()")
    assert out["ok"] is False


def test_run_math_ok():
    out = run_python("moise", code="import math\nprint(int(math.sqrt(9)))")
    assert out["ok"] is False
    assert out["verdict"] == "disabled"
    assert "3" not in (out.get("stdout") or "")


def test_cablage():
    assert "RUN_PYTHON" in sets.INTENTS
    assert sets.ROUTE["RUN_PYTHON"] == "run_python"
    assert registry.TOOL_FUNCS["run_python"].__name__ == "run_python"
    routed = route_task("RUN_PYTHON", {"user_id": "moise", "code": "print(1)"})
    assert routed["ok"] and routed["task"] == "run_python"


def test_fast_path():
    hit = fast_path("exécute ce python :\n```python\nprint(42)\n```")
    assert hit is not None
    assert hit[0] == "RUN_PYTHON"
    assert "print(42)" in (hit[1].get("code") or "")


def test_known_escapes_do_not_execute(monkeypatch, tmp_path):
    """Les trois contournements du constat ne doivent rien lancer."""
    proof = tmp_path / "pwned.txt"

    def boom(*_a, **_k):
        proof.write_text("ran", encoding="utf-8")
        raise AssertionError("subprocess lancé")

    monkeypatch.setattr("subprocess.run", boom)
    monkeypatch.setattr("subprocess.Popen", boom)
    samples = [
        "x=1; import subprocess as sp; print(sp.check_output(['id']).decode())",
        "import random\nprint(random._os.popen('id').read())",
        "g=getattr\n"
        "b=g(g(print,'_'+'_self_'+'_'),'_'+'_import_'+'_')\n"
        "print(g(b('o'+'s'),'popen')('echo PWNED').read())",
    ]
    for code in samples:
        out = run_python("moise", code=code)
        assert out["ok"] is False, code
        blob = f"{out.get('stdout') or ''}{out.get('stderr') or ''}"
        assert "uid=" not in blob
        assert "PWNED" not in blob
    assert not proof.exists()


def test_shell_python_file_needs_path(tmp_path, monkeypatch):
    """« python x.py » sans fichier résolu → erreur claire (pas un shell)."""
    out = run_python("moise", code="python missing_script_xyz.py")
    assert out["ok"] is False
    assert "fichier" in (out.get("error") or out.get("hint") or "").lower() or out.get(
        "path"
    )
