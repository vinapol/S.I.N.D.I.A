"""Tests cœur IDE — fake backend + marqueur sandbox."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ide import config
from ide.backend_fake import FakeBackend
from ide.paths import PathError, resolve_in_workspace
from ide.probe import probe_all
from ide.service import IdeService, reset_ide_service_for_tests
from ide import fs_ops, workspace

UID = "test-core"


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "1")  # 1 MiB soft — tests quota
    monkeypatch.setenv("IDE_OUTPUT_MAX_BYTES", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    config.reload_from_env()
    reset_ide_service_for_tests()
    yield root
    reset_ide_service_for_tests()
    monkeypatch.setenv("IDE_ENABLED", "0")
    monkeypatch.setenv("IDE_BACKEND", "none")
    config.reload_from_env()


@pytest.fixture()
def svc(ide_root):
    backend = FakeBackend(root=ide_root)
    return IdeService(backend=backend, force_enabled=True)


def test_workspace_create_write_read_exec(svc, ide_root):
    created = svc.create_workspace("demo1", user_id=UID)
    assert created["status"] == "ok"
    assert (ide_root / "ws" / UID / "demo1").is_dir()

    w = svc.write_file("demo1", "hello.txt", "bonjour", user_id=UID)
    assert w["status"] == "ok"
    r = svc.read_file("demo1", "hello.txt", user_id=UID)
    assert r["status"] == "ok"
    assert "bonjour" in (r.get("content") or r.get("stdout") or "")

    ex = svc.exec("demo1", ["echo", "sindia-ide"], user_id=UID)
    assert ex["status"] == "ok"
    assert "sindia-ide" in (ex.get("stdout") or "")
    assert ex.get("exit_code") == 0


def test_symlink_escape_rejected(svc, ide_root, tmp_path):
    svc.create_workspace("esc", user_id=UID)
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    ws = ide_root / "ws" / UID / "esc"
    link = ws / "leak"
    link.symlink_to(secret)

    with pytest.raises(PathError):
        resolve_in_workspace("esc", "leak", must_exist=True, user_id=UID)

    r = svc.read_file("esc", "leak", user_id=UID)
    assert r["status"] == "error"
    assert "TOPSECRET" not in str(r)


def test_output_truncation(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_OUTPUT_MAX_BYTES", "32")
    config.reload_from_env()
    svc.create_workspace("trunc", user_id=UID)
    # echo a long string
    long = "X" * 200
    ex = svc.exec("trunc", ["python3", "-c", f"print({long!r})"], user_id=UID)
    out = ex.get("stdout") or ""
    assert len(out.encode("utf-8")) <= config.IDE_OUTPUT_MAX_BYTES + 32  # margin for marker
    assert "truncated" in out or len(out.encode("utf-8")) <= 32 + 20


def test_quota_soft_block(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_DISK_MB", "1")
    config.reload_from_env()
    svc.create_workspace("quota", user_id=UID)
    # 1 MiB limit — write ~1.2 MiB should block (or second write)
    chunk = b"a" * (512 * 1024)
    first = svc.write_file("quota", "a.bin", chunk, user_id=UID)
    assert first["status"] == "ok"
    second = svc.write_file("quota", "b.bin", chunk, user_id=UID)
    # 512k + 512k = 1MiB exact may pass; third must block
    third = svc.write_file("quota", "c.bin", chunk, user_id=UID)
    assert third["status"] == "error"
    assert "quota" in (third.get("error") or "").lower() or "dépassé" in (
        third.get("error") or ""
    )


def test_disabled_when_ide_enabled_0(ide_root, monkeypatch):
    monkeypatch.setenv("IDE_ENABLED", "0")
    config.reload_from_env()
    backend = FakeBackend(root=ide_root)
    svc = IdeService(backend=backend, force_enabled=None)
    # force_enabled None → lit config
    assert svc.enabled is False
    out = svc.create_workspace("nope", user_id=UID)
    assert out["status"] == "error"
    assert "désactivé" in (out.get("error") or "").lower() or "IDE" in (
        out.get("error") or ""
    )


def test_status_shape(svc):
    st = svc.status()
    assert st["status"] == "ok"
    assert "probe" in st
    probe = st["probe"]
    assert "selected" in probe
    assert "podman" in probe
    assert "bwrap" in probe


def test_apply_patch_simple(svc):
    svc.create_workspace("patch", user_id=UID)
    svc.write_file("patch", "f.txt", "line1\nline2\nline3\n", user_id=UID)
    diff = """--- a/f.txt
+++ b/f.txt
@@ -1,3 +1,3 @@
 line1
-line2
+LINE2
 line3
"""
    out = svc.apply_patch("patch", diff, user_id=UID)
    assert out["status"] == "ok"
    r = svc.read_file("patch", "f.txt", user_id=UID)
    assert "LINE2" in (r.get("content") or "")


def _backend_available() -> str | None:
    data = probe_all()
    for name in ("podman", "bwrap"):
        if (data.get(name) or {}).get("available"):
            return name
    # Also try forcing probe regardless of IDE_BACKEND prefer
    from ide.probe import probe_bwrap, probe_podman

    if probe_podman().get("available"):
        return "podman"
    if probe_bwrap().get("available"):
        return "bwrap"
    return None


@pytest.mark.sandbox
def test_sandbox_symlink_escape_real_backend(tmp_path, monkeypatch):
    """Échappement symlink sous backend réel — skip si aucun backend."""
    available = _backend_available()
    if not available:
        pytest.skip("aucun backend IDE (podman/bwrap) disponible")

    root = tmp_path / "ide-sandbox"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", available)
    config.reload_from_env()

    if available == "podman":
        from ide.backend_podman import PodmanBackend

        backend = PodmanBackend()
    else:
        from ide.backend_bwrap import BwrapBackend

        backend = BwrapBackend()

    svc = IdeService(backend=backend, force_enabled=True)
    svc.create_workspace("sbx", user_id=UID)
    secret = tmp_path / "secret.txt"
    secret.write_text("LEAKME", encoding="utf-8")
    link = root / "ws" / UID / "sbx" / "out"
    link.symlink_to(secret)

    r = svc.read_file("sbx", "out", user_id=UID)
    assert r["status"] == "error"
    assert "LEAKME" not in str(r)

    # exec cat via symlink doit aussi échouer ou ne pas fuiter hors /ws
    # (podman voit le symlink dans le mount — cible hors mount = broken)
    ex = svc.exec("sbx", ["cat", "out"], user_id=UID)
    assert "LEAKME" not in (ex.get("stdout") or "")


def test_workspace_isolation_between_users(svc, ide_root):
    svc.create_workspace("shared", user_id="alice")
    svc.write_file("shared", "secret.txt", "alice-data", user_id="alice")
    # bob ne voit pas le workspace alice
    listed = svc.list_workspaces(user_id="bob")
    assert listed["status"] == "ok"
    slugs = [w["slug"] for w in (listed.get("workspaces") or [])]
    assert "shared" not in slugs
    # lecture croisée échoue
    r = svc.read_file("shared", "secret.txt", user_id="bob")
    assert r["status"] == "error"


def test_fake_backend_refused_outside_pytest(monkeypatch, ide_root):
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    config.reload_from_env()
    # Simule hors pytest : probe refuse fake
    import os
    # PYTEST_CURRENT_TEST is set by pytest itself — temporarily clear for probe
    old = os.environ.pop("PYTEST_CURRENT_TEST", None)
    try:
        probed = probe_all()
        assert probed.get("selected") != "fake"
        assert "refusé" in (probed.get("reason") or "").lower() or probed.get("selected") == "disabled"
    finally:
        if old is not None:
            os.environ["PYTEST_CURRENT_TEST"] = old
        config.reload_from_env()
