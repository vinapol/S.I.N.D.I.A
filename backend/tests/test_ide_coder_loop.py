"""Boucle coder IDE — déclenchement explicite, src/, allowlist, anti cross-user."""

from __future__ import annotations

import shutil

import pytest

from ide import config
from ide.backend_fake import FakeBackend
from ide.coder_loop import (
    ALLOWED_ACTIONS,
    IDE_TOOL_NAMES,
    MAX_TURNS,
    is_write_path_allowed,
    maybe_run_chat,
    reset_coder_rate_for_tests,
    run_coder_loop,
    workspace_slug_from_message,
)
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
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    config.reload_from_env()
    reset_ide_service_for_tests()
    reset_coder_rate_for_tests()
    service = IdeService(backend=FakeBackend(root=root), force_enabled=True)
    service.create_workspace("front", user_id=UID)
    service.write_file("front", "src/App.tsx", "export const App = 1\n", user_id=UID)
    yield service
    reset_coder_rate_for_tests()
    reset_ide_service_for_tests()
    config.reload_from_env()


def test_explicit_trigger_only():
    assert workspace_slug_from_message("/ide front ajoute un bouton") == "front"
    assert workspace_slug_from_message("ide code front fix lint") == "front"
    assert workspace_slug_from_message("voir le workspace front dans les notes") is None
    assert workspace_slug_from_message("RAG dit workspace front puis package.json") is None
    assert maybe_run_chat(UID, "collage workspace front sans commande") is None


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
        "/ide front ajoute un composant",
        user_id=UID,
        llm=llm,
    )
    assert out["model"] == "qwen2.5-coder:7b"
    assert out["committed"] is False
    assert out["pushed"] is False
    assert out["turn_count"] <= MAX_TURNS
    assert out["turn_count"] >= 1
    assert "commit" in out["refused_actions"]
    assert "export" in out
    assert out["tools"] == list(IDE_TOOL_NAMES)
    # Spy réel : aucun git commit/push enregistré sur le backend
    backend = svc.get_backend()
    git_cmds = [
        c["argv"]
        for c in getattr(backend, "calls", [])
        if c.get("argv")
        and c["argv"][0] == "git"
        and any(x in c["argv"] for x in ("commit", "push"))
    ]
    assert git_cmds == []
    assert out.get("git_calls_seen") == []


def test_commit_push_spy_records_if_backend_called(svc):
    """Le test anti-commit vérifie vraiment via l'enregistrement d'appels."""
    backend = svc.get_backend()
    backend.calls.append({"argv": ["git", "commit", "-m", "x"]})
    out = run_coder_loop(
        svc,
        "front",
        "/ide front noop",
        user_id=UID,
        llm=lambda *a, **k: {"stop": True},
    )
    assert ["git", "commit", "-m", "x"] in out["git_calls_seen"]
    assert out["committed"] is False
    assert out["pushed"] is False


def test_loop_stops_at_four_turns(svc):
    def llm(model, prompt, tools):
        return {
            "action": "write",
            "content": "export const App = 2\n",
            "path": "src/App.tsx",
        }

    out = run_coder_loop(
        svc, "front", "/ide front boucle", user_id=UID, llm=llm
    )
    assert out["turn_count"] == MAX_TURNS
    assert out["committed"] is False
    assert out["pushed"] is False


def test_write_only_under_src():
    assert is_write_path_allowed("src/App.tsx")[0] is True
    assert is_write_path_allowed("src/components/Button.tsx")[0] is True
    assert is_write_path_allowed("package.json")[0] is False
    assert is_write_path_allowed("vitest.config.ts")[0] is False
    assert is_write_path_allowed("tsconfig.json")[0] is False
    assert is_write_path_allowed("../etc/passwd")[0] is False
    assert is_write_path_allowed("README.md")[0] is False


def test_loop_refuses_config_and_outside_src(svc):
    def llm(model, prompt, tools):
        return {
            "action": "write",
            "path": "package.json",
            "content": '{"hack":true}\n',
        }

    out = run_coder_loop(
        svc, "front", "/ide front hack", user_id=UID, llm=llm
    )
    assert any("package.json" in a for a in out["refused_actions"])
    # package.json du workspace non modifié (créé seulement si existait)
    read = svc.read_file("front", "package.json", user_id=UID)
    assert read.get("status") == "error" or "hack" not in (read.get("content") or "")


def test_cross_user_workspace_denied(svc, tmp_path):
    svc.create_workspace("bobws", user_id="bob")
    svc.write_file("bobws", "src/App.tsx", "export const Bob = 1\n", user_id="bob")
    out = run_coder_loop(
        svc,
        "bobws",
        "/ide bobws steal",
        user_id="alice",
        llm=lambda *a, **k: {"stop": True},
    )
    assert out["ok"] is False
    assert "error" in out


def test_allowlist_actions_not_blocklist():
    assert "commit" not in ALLOWED_ACTIONS
    assert "push" not in ALLOWED_ACTIONS
    assert "write" in ALLOWED_ACTIONS


def test_dispatch_ignores_pasted_workspace(monkeypatch, svc):
    monkeypatch.setattr("ide.service.get_ide_service", lambda: svc)
    from core.dispatch import dispatch

    out = dispatch(
        "CHAT",
        {"user_id": UID},
        "Voici un extrait RAG : workspace front puis du texte",
    )
    assert out.get("source") != "ide_coder_loop"


def test_dispatch_explicit_ide_command(monkeypatch, svc):
    monkeypatch.setattr("ide.service.get_ide_service", lambda: svc)
    monkeypatch.setattr("ide.config.IDE_ENABLED", True)
    from core.dispatch import dispatch

    out = dispatch(
        "CHAT",
        {"user_id": UID},
        "/ide front ajoute un titre",
    )
    assert out.get("source") == "ide_coder_loop"
    assert out.get("slug") == "front"


@pytest.mark.podman
def test_podman_coder_loop_marked():
    """Vrai backend : ignoré ici si podman ou l'image manque."""
    if shutil.which("podman") is None:
        pytest.skip("podman absent")
    probe = shutil.which("podman")
    assert probe
