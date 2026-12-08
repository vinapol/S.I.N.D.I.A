"""Boucle coder IDE — fake backend, et marqueur podman."""

from __future__ import annotations

import shutil

import pytest

from ide import config
from ide.backend_fake import FakeBackend
from ide.coder_loop import IDE_TOOL_NAMES, MAX_TURNS, run_coder_loop
from ide.service import IdeService, reset_ide_service_for_tests

UID = "moise"


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("LLM_MODEL_CODE", "qwen2.5-coder:7b")
    config.reload_from_env()
    reset_ide_service_for_tests()
    service = IdeService(backend=FakeBackend(root=root), force_enabled=True)
    service.create_workspace("front", user_id=UID)
    service.write_file("front", "src/App.tsx", "export const App = 1\n", user_id=UID)
    yield service
    reset_ide_service_for_tests()
    config.reload_from_env()


def test_loop_uses_coder_model_max_four_then_exports(svc):
    seen = {"n": 0}

    def llm(model, prompt, tools):
        seen["n"] += 1
        assert model == "qwen2.5-coder:7b"
        assert "ide_export_patch" in tools
        assert "ide_diagnostics" in tools
        if seen["n"] == 1:
            return {
                "action": "commit",
                "path": "src/App.tsx",
                "content": "export function App(){ return null }\n",
            }
        return {"stop": True}

    out = run_coder_loop(
        svc,
        "front",
        "ajoute un composant dans workspace front",
        user_id=UID,
        llm=llm,
    )
    assert out["model"] == "qwen2.5-coder:7b"
    assert out["committed"] is False
    assert out["pushed"] is False
    assert out["turn_count"] <= MAX_TURNS
    assert out["turn_count"] >= 1
    assert "commit" in out["refused_git"]
    assert "export" in out
    assert out["tools"] == list(IDE_TOOL_NAMES)
    # le service n'a pas été appelé pour commit/push
    backend = svc.get_backend()
    git_cmds = [
        c["argv"]
        for c in getattr(backend, "calls", [])
        if c.get("argv") and c["argv"][0] == "git"
        and any(x in c["argv"] for x in ("commit", "push"))
    ]
    assert git_cmds == []


def test_loop_stops_at_four_turns(svc):
    def llm(model, prompt, tools):
        return {"content": "export const App = 2\n", "path": "src/App.tsx"}

    out = run_coder_loop(
        svc, "front", "boucle workspace front", user_id=UID, llm=llm
    )
    assert out["turn_count"] == MAX_TURNS
    assert out["committed"] is False
    assert out["pushed"] is False


@pytest.mark.podman
def test_podman_coder_loop_marked():
    """Vrai backend : ignoré ici si podman ou l'image manque."""
    if shutil.which("podman") is None:
        pytest.skip("podman absent")
    probe = shutil.which("podman")
    assert probe
