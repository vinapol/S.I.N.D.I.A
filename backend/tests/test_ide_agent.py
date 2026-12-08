"""Tests intégration agent ↔ IDE (wrappers, HITL, run_python, effects, export)."""

from __future__ import annotations

import hashlib

import pytest

from ide import config, export_ops, effects
from ide.backend_fake import FakeBackend
from ide.service import IdeService, reset_ide_service_for_tests
from memory.trust import wrap_untrusted_data
from tools import ide_tools, run_python as run_python_mod
from tools import registry


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "1")
    monkeypatch.setenv("IDE_OUTPUT_MAX_BYTES", "65536")
    # .env local peut avoir AUTH_ENABLED=1 : hors requête HTTP, forcer off.
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    config.reload_from_env()
    reset_ide_service_for_tests()
    yield root
    reset_ide_service_for_tests()
    # Empêche la fuite IDE_ENABLED=1 vers les tests suivants (globals config).
    monkeypatch.setenv("IDE_ENABLED", "0")
    monkeypatch.setenv("IDE_BACKEND", "none")
    config.reload_from_env()


@pytest.fixture()
def svc(ide_root, monkeypatch):
    backend = FakeBackend(root=ide_root)
    service = IdeService(backend=backend, force_enabled=True)

    def _get():
        return service

    monkeypatch.setattr(ide_tools, "get_ide_service", _get)
    monkeypatch.setattr("ide.service.get_ide_service", _get)
    return service


def test_registry_has_ide_tools():
    for name in (
        "ide_workspace_create",
        "ide_fs_read",
        "ide_exec",
        "ide_install",
        "ide_export_patch",
        "ide_clone_repo",
    ):
        assert name in registry.TOOL_FUNCS
        assert name in registry.TOOL_META


def test_wrappers_never_raise_and_wrap_untrusted(svc, ide_root, monkeypatch):
    created = ide_tools.ide_workspace_create("moise", slug="agent1")
    assert created["status"] == "ok"

    # Avec IDE_REQUIRE_HITL=1 : write/exec passent par le gate (pas de bypass LLM).
    blocked = ide_tools.ide_fs_write(
        "moise", slug="agent1", path="note.txt", content="hello-ide"
    )
    assert blocked["status"] == "needs_hitl"

    blocked_ex = ide_tools.ide_exec("moise", slug="agent1", argv=["echo", "pong"])
    assert blocked_ex["status"] == "needs_hitl"

    # Sans HITL : écriture + lecture encapsulée + exec.
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    config.reload_from_env()

    written = ide_tools.ide_fs_write(
        "moise", slug="agent1", path="note.txt", content="hello-ide"
    )
    assert written["status"] == "ok"
    assert written.get("effect_ok") is True

    read = ide_tools.ide_fs_read("moise", slug="agent1", path="note.txt")
    assert read["status"] == "ok"
    content = read.get("content") or ""
    assert "donnees_non_fiables" in content
    assert 'source="ide"' in content
    assert "hello-ide" in content

    ex = ide_tools.ide_exec("moise", slug="agent1", argv=["echo", "pong"])
    assert ex["status"] == "ok"
    assert "donnees_non_fiables" in (ex.get("stdout") or "")
    assert "pong" in (ex.get("stdout") or "")


def test_hitl_bypass_ignored_on_delete_and_export(svc, ide_root, monkeypatch):
    ide_tools.ide_workspace_create("moise", slug="hitlws")
    # LLM injecte approved/hitl_bypass via **kwargs → strip → needs_hitl
    out = ide_tools.ide_workspace_delete(
        "moise",
        slug="hitlws",
        **{"hitl_bypass": True, "approved": True},
    )
    assert out["status"] == "needs_hitl"

    export = ide_tools.ide_export_patch(
        "moise",
        slug="hitlws",
        **{"hitl_bypass": True, "approved": True},
    )
    assert export["status"] == "needs_hitl"

    clone = ide_tools.ide_clone_repo(
        "moise",
        slug="hitlws",
        url="https://example.com/repo.git",
        **{"hitl_bypass": True, "approved": True},
    )
    assert clone["status"] == "needs_hitl"


def test_install_hitl_bypass_ignored(svc, ide_root):
    ide_tools.ide_workspace_create("moise", slug="inst")
    out = ide_tools.ide_install(
        "moise",
        slug="inst",
        manager="pip",
        packages=["requests==2.32.0"],
        **{"hitl_bypass": True, "approved": True},
    )
    # approved stripped from kwargs → install_ops needs_hitl
    assert out["status"] == "needs_hitl"


def test_export_patch_sensitive_flags(svc, ide_root):
    svc.create_workspace("exp")
    patch = (
        "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
        "--- a/.github/workflows/ci.yml\n"
        "+++ b/.github/workflows/ci.yml\n"
        "@@ -0,0 +1 @@\n"
        "+name: ci\n"
        "diff --git a/Makefile b/Makefile\n"
        "--- a/Makefile\n"
        "+++ b/Makefile\n"
        "@@ -0,0 +1 @@\n"
        "+all:\n"
        "diff --git a/scripts/deploy.sh b/scripts/deploy.sh\n"
        "new file mode 100755\n"
        "--- /dev/null\n"
        "+++ b/scripts/deploy.sh\n"
        "@@ -0,0 +1 @@\n"
        "+#!/bin/sh\n"
    )
    flagged = export_ops.flag_sensitive_paths("exp", patch)
    paths = {f["path"] for f in flagged}
    assert any(".github" in p for p in paths)
    assert any(p.endswith("Makefile") or p == "Makefile" for p in paths)
    assert any("scripts/" in p for p in paths)
    reasons = {r for f in flagged for r in f["reasons"]}
    assert reasons  # non vide


def test_clone_refuses_host_directory(svc, tmp_path, ide_root):
    host_dir = tmp_path / "local_repo"
    host_dir.mkdir()
    (host_dir / "README").write_text("x", encoding="utf-8")
    svc.create_workspace("cl", user_id="moise")
    out = svc.clone_repo(
        "cl",
        url=str(host_dir),
        approved=True,
        user_id="moise",
    )
    assert out["status"] == "error"
    assert "refus" in (out.get("error") or "").lower() or out.get("rejected")


def test_effects_verify_write(svc, ide_root):
    svc.create_workspace("eff", user_id="moise")
    body = "effet-ok"
    svc.write_file("eff", "a.txt", body, user_id="moise")
    want = hashlib.sha256(body.encode()).hexdigest()
    v = effects.verify_write("eff", "a.txt", expected_sha256=want, user_id="moise")
    assert v["verified"] is True
    bad = effects.verify_write("eff", "a.txt", expected_sha256="0" * 64, user_id="moise")
    assert bad["verified"] is False


def test_effects_verify_exec():
    ok = effects.verify_exec({"exit_code": 0, "status": "ok"}, expect_exit=0)
    assert ok["verified"] is True
    bad = effects.verify_exec({"exit_code": 1, "status": "ok"}, expect_exit=0)
    assert bad["verified"] is False


def test_run_python_ide_requires_hitl(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "1")
    config.reload_from_env()
    import ide.service as ide_service_mod

    monkeypatch.setattr(ide_service_mod, "get_ide_service", lambda: svc)
    out = run_python_mod.run_python("moise", code="print('ide-hello')")
    assert out.get("via") == "ide"
    assert out.get("needs_hitl") is True or out.get("verdict") == "needs_hitl"
    assert out.get("ok") is False


def test_run_python_ide_path_real(svc, ide_root, monkeypatch):
    """Chemin réel _try_run_via_ide avec service monkeypatché (HITL off)."""
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    config.reload_from_env()
    import ide.service as ide_service_mod

    monkeypatch.setattr(ide_service_mod, "get_ide_service", lambda: svc)

    out = run_python_mod.run_python("moise", code="print('ide-hello')")
    assert out.get("via") == "ide"
    assert out.get("ok") is True
    assert "ide-hello" in (out.get("stdout") or "")
    assert "donnees_non_fiables" in (out.get("stdout") or "")
    # Workspace pyrun éphémère nettoyé
    ws_root = ide_root / "ws" / "moise"
    if ws_root.is_dir():
        leftovers = [p for p in ws_root.iterdir() if p.name.startswith("pyrun-")]
        assert leftovers == []


def test_wrap_marker_matches_trust_helper():
    wrapped = wrap_untrusted_data("x", source="ide")
    assert wrapped.startswith("<donnees_non_fiables")
    assert 'source="ide"' in wrapped


def test_approved_delete_via_service(svc, ide_root):
    """Post-HITL : le serveur appelle IdeService, pas un flag LLM approved."""
    ide_tools.ide_workspace_create("moise", slug="todel")
    blocked = ide_tools.ide_workspace_delete("moise", slug="todel")
    assert blocked["status"] == "needs_hitl"
    out = svc.delete_workspace("todel", confirm=True, user_id="moise")
    assert out["status"] == "ok"
    assert out.get("deleted") is True
