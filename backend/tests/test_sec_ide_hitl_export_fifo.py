"""Correctifs Avant IDE : M4/M6/M8/M13–M16 (hors M5/M7 déjà verts)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ide import approvals
from ide.diagnostics import _resolve_lint_argv
from ide.export_ops import export_patch
from ide.npm_lock_validate import assert_package_json_unchanged, sha256_file
from ide.paths import set_active_user_id, reset_active_user_id
from ide.backend_fake import FakeBackend
from ide import config
from ide.service import IdeService, reset_ide_service_for_tests


@pytest.fixture
def ide_env(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "1")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    config.reload_from_env()
    reset_ide_service_for_tests()
    approvals.clear_approvals()
    svc = IdeService(backend=FakeBackend(root=root), force_enabled=True)
    yield svc, root
    reset_ide_service_for_tests()
    approvals.clear_approvals()
    config.reload_from_env()


def test_m8_export_uses_no_textconv(ide_env):
    svc, _root = ide_env
    uid = "alice"
    svc.create_workspace("exp", user_id=uid)
    token = set_active_user_id(uid)
    try:
        backend = svc.get_backend()
        out = export_patch(backend, "exp")
    finally:
        reset_active_user_id(token)
    # FakeBackend enregistre les argv
    calls = getattr(backend, "calls", []) or []
    git_diffs = [
        c.get("argv")
        for c in calls
        if isinstance(c, dict) and (c.get("argv") or [None])[0] == "git"
    ]
    assert git_diffs, "git diff attendu"
    assert any("--no-textconv" in argv for argv in git_diffs)


def test_m13_tsc_prefers_local_or_no_install(tmp_path):
    ws = tmp_path
    bin_dir = ws / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    tsc = bin_dir / "tsc"
    tsc.write_text("#!/bin/sh\n", encoding="utf-8")
    tsc.chmod(0o755)
    argv = _resolve_lint_argv(ws, "tsc", ["tsc", "--noEmit"])
    assert argv[0] == str(tsc)

    empty = tmp_path / "empty"
    empty.mkdir()
    argv2 = _resolve_lint_argv(empty, "tsc", ["tsc", "--noEmit"])
    assert argv2[:2] == ["npx", "--no-install"]


def test_m4_package_json_hash_mismatch(tmp_path):
    pkg = tmp_path / "package.json"
    pkg.write_text('{"name":"a"}', encoding="utf-8")
    digest = sha256_file(pkg)
    pkg.write_text('{"name":"b"}', encoding="utf-8")
    with pytest.raises(Exception, match="package_json_sha256"):
        assert_package_json_unchanged(pkg, digest)


def test_m6_run_python_enqueues_hitl(ide_env, monkeypatch):
    from tools.run_python import run_python

    svc, _root = ide_env
    monkeypatch.setattr("ide.service.get_ide_service", lambda: svc)
    out = run_python("alice", code="print(1)")
    assert out.get("needs_hitl") is True
    assert out.get("approval_id")
    assert "code" not in out
