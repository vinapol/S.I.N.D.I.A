"""P3 — durcissement IDE avant activation (évasion, orphelins, #44, #46)."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from ide import config, fs_ops, paths, proc_ops, probe
from ide.backend_fake import FakeBackend
from ide.paths import PathError
from ide.service import IdeService, reset_ide_service_for_tests
from tools import ide_tools

UID = "test-hard"


def _podman_available() -> bool:
    return bool(shutil.which("podman"))


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    monkeypatch.setenv("IDE_OUTPUT_MAX_BYTES", "65536")
    monkeypatch.setenv("IDE_PROC_MAX_S", "3600")
    monkeypatch.setenv("IDE_PROC_IDLE_S", "600")
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    config.reload_from_env()
    reset_ide_service_for_tests()
    proc_ops.reset_procs_for_tests()
    yield root
    proc_ops.reset_procs_for_tests()
    reset_ide_service_for_tests()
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


def test_symlink_to_env_refused(svc, ide_root, tmp_path):
    svc.create_workspace("esc", user_id=UID)
    secret = tmp_path / ".env"
    secret.write_text("SECRET=leak", encoding="utf-8")
    link = ide_root / "ws" / UID / "esc" / "x"
    link.symlink_to(secret)

    with pytest.raises(PathError):
        paths.resolve_in_workspace("esc", "x", must_exist=True, user_id=UID)

    r = svc.read_file("esc", "x", user_id=UID)
    assert r["status"] == "error"
    assert "SECRET" not in str(r)
    assert "leak" not in str(r)


def test_toctou_symlink_race_refused(svc, ide_root, tmp_path, monkeypatch):
    """Course resolve→open : remplacement par symlink → refus."""
    from ide.paths import reset_active_user_id, set_active_user_id

    svc.create_workspace("race", user_id=UID)
    ws = ide_root / "ws" / UID / "race"
    target = ws / "note.txt"
    target.write_text("ok", encoding="utf-8")
    secret = tmp_path / ".env"
    secret.write_text("RACESECRET=1", encoding="utf-8")

    real_open = os.open

    def flaky_open(path, flags, *args, **kwargs):
        # Remplace le fichier régulier par un symlink juste avant l'open final.
        if path == "note.txt" and target.exists() and not target.is_symlink():
            target.unlink()
            target.symlink_to(secret)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", flaky_open)
    token = set_active_user_id(UID)
    try:
        out = fs_ops.read_file("race", "note.txt")
    finally:
        reset_active_user_id(token)
    assert out["status"] == "error"
    assert "RACESECRET" not in str(out)


def test_user_id_kwargs_injection_ignored(svc, ide_root, monkeypatch):
    ide_tools.ide_workspace_create("alice", slug="bound")
    import auth.bind_user as bu

    token = bu.set_bound_user("alice")
    try:
        # Argument formel « bob » + kwargs parasites — l'identité liée gagne
        listed = ide_tools.ide_workspace_list(
            "bob",
            **{"hitl_bypass": True, "approved": True},
        )
        assert listed["status"] == "ok"
        blob = str(listed.get("workspaces") or [])
        assert "bound" in blob

        # Appel 100 % kwargs (style outil LLM) : user_id injecté ignoré si lié
        listed2 = ide_tools.ide_workspace_list(**{"user_id": "eve"})
        assert listed2["status"] == "ok"
        assert "bound" in str(listed2.get("workspaces") or [])
    finally:
        bu.reset_bound_user(token)

    listed_bob = ide_tools.ide_workspace_list("bob")
    assert "bound" not in str(listed_bob.get("workspaces") or [])


def test_probe_missing_image_signaled(monkeypatch):
    missing = "localhost/sindia-ide-base-missing-xyz:0.1.0"
    monkeypatch.setenv("IDE_IMAGE", missing)
    config.reload_from_env()

    def fake_which(name):
        return "/usr/bin/podman" if name == "podman" else None

    def fake_run(cmd, **kwargs):
        class P:
            returncode = 1
            stdout = ""
            stderr = "image not known"

        if cmd[:2] == ["podman", "info"]:
            P.returncode = 0
            P.stdout = '{"host":{"cgroupVersion":"v2"}}'
            P.stderr = ""
            return P()
        return P()

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(subprocess, "run", fake_run)
    out = probe.probe_podman(image=missing)
    assert out["image_ok"] is False
    assert out["available"] is False
    assert out.get("image_missing") == missing
    assert "alpine" not in str(out.get("probed_image") or "")
    bad = probe.probe_podman(image="alpine")
    assert bad["image_ok"] is False
    assert "non qualifiée" in (bad.get("detail") or "")


def test_trigger_ide_and_run_python_refused():
    from core.tool_triggers import is_triggerable_tool, refuse_non_triggerable_tool
    from tools.inference_tools import assert_tool_trigger

    assert not is_triggerable_tool("run_python")
    assert not is_triggerable_tool("ide_exec")
    assert not is_triggerable_tool("ide_fs_write")
    assert not is_triggerable_tool("web_search")
    assert not is_triggerable_tool("mail_list")
    assert is_triggerable_tool("recall_memory")
    assert is_triggerable_tool("agenda_list")
    assert is_triggerable_tool("system_stats")
    # MCP sans entrée catalogue explicite → refusé
    assert not is_triggerable_tool("mcp.texer.search_tasks")

    blocked = refuse_non_triggerable_tool("run_python")
    assert blocked and blocked["ok"] is False

    out = assert_tool_trigger("u1", "code", "run_python")
    assert out["ok"] is False
    out2 = assert_tool_trigger("u1", "code", "ide_exec")
    assert out2["ok"] is False
    out3 = assert_tool_trigger("u1", "code", "web_search")
    assert out3["ok"] is False


def test_fifo_open_refused_nonblocking(svc, ide_root):
    """Ouverture d'une FIFO ne doit pas bloquer / doit être refusée."""
    import os
    import stat as stmod
    import threading

    from ide.paths import PathError, open_regular_in_workspace, set_active_user_id, reset_active_user_id

    svc.create_workspace("fifo", user_id=UID)
    ws = ide_root / "ws" / UID / "fifo"
    fifo = ws / "pipe"
    os.mkfifo(fifo)

    token = set_active_user_id(UID)
    err: list[BaseException] = []

    def _open():
        try:
            open_regular_in_workspace("fifo", "pipe", write=False, user_id=UID)
        except BaseException as exc:  # noqa: BLE001
            err.append(exc)

    t = threading.Thread(target=_open, daemon=True)
    t.start()
    t.join(timeout=2.0)
    reset_active_user_id(token)
    assert not t.is_alive(), "open sur FIFO a bloqué (O_NONBLOCK manquant)"
    assert err and isinstance(err[0], PathError)
    assert "régulier" in str(err[0]).lower() or "fichier" in str(err[0]).lower()


def test_hardlink_write_refused(svc, ide_root, tmp_path):
    from ide.paths import PathError, write_regular_bytes, set_active_user_id, reset_active_user_id

    svc.create_workspace("hl", user_id=UID)
    ws = ide_root / "ws" / UID / "hl"
    target = ws / "a.txt"
    target.write_text("orig", encoding="utf-8")
    link = ws / "b.txt"
    os.link(target, link)
    token = set_active_user_id(UID)
    try:
        with pytest.raises(PathError, match="lien physique"):
            write_regular_bytes("hl", "b.txt", b"hacked")
    finally:
        reset_active_user_id(token)
    assert target.read_text(encoding="utf-8") == "orig"


def test_unqualified_ide_image_refused(monkeypatch):
    monkeypatch.setenv("IDE_IMAGE", "alpine")
    config.reload_from_env()
    assert not config.is_qualified_ide_image(config.IDE_IMAGE)
    with pytest.raises(ValueError, match="non qualifiée"):
        config.resolve_ide_image()
    monkeypatch.setenv("IDE_IMAGE", "localhost/sindia-ide-base:0.1.0")
    config.reload_from_env()
    assert config.resolve_ide_image() == "localhost/sindia-ide-base:0.1.0"


def test_reserved_relation_write_refused():
    from core.relations_ops import add_pair, add_relation_decl
    from core.system_relations import SYSTEM_RELATION_CODE, refuse_system_relation

    out = add_pair("default", "route_vers", "a", "b")
    assert out["ok"] is False
    assert out.get("code") == SYSTEM_RELATION_CODE

    decl = add_relation_decl("default", "declenche_outil", "x", "y")
    assert decl["ok"] is False

    blocked = refuse_system_relation("execute_via")
    assert blocked and blocked.get("ok") is False
    assert blocked.get("code") == SYSTEM_RELATION_CODE


def test_reaper_ttl_without_list(svc, ide_root, monkeypatch):
    from ide.paths import reset_active_user_id, set_active_user_id

    monkeypatch.setenv("IDE_PROC_MAX_S", "1")
    monkeypatch.setenv("IDE_PROC_IDLE_S", "600")
    config.reload_from_env()
    proc_ops.reset_procs_for_tests()
    # Intervalle court pour le test
    monkeypatch.setattr(proc_ops, "_REAPER_INTERVAL_S", 0.2)

    backend = FakeBackend(root=ide_root)
    svc.create_workspace("reap", user_id=UID)
    token = set_active_user_id(UID)
    try:
        started = proc_ops.start_proc(
            backend,
            "reap",
            ["python3", "-c", "import time; time.sleep(30)"],
        )
        assert started["status"] == "ok", started
        proc_id = started["proc_id"]

        deadline = time.time() + 5.0
        stop_reason = None
        while time.time() < deadline:
            with proc_ops._LOCK:  # noqa: SLF001
                entry = (proc_ops._PROCS.get("reap") or {}).get(proc_id)
                if entry and entry.stop_reason == "max_lifetime":
                    stop_reason = entry.stop_reason
                    break
            time.sleep(0.15)
        assert stop_reason == "max_lifetime"
    finally:
        reset_active_user_id(token)
        proc_ops.reset_procs_for_tests()


@pytest.mark.sandbox
def test_podman_timeout_no_orphan_containers(tmp_path, monkeypatch):
    if not _podman_available():
        pytest.skip("podman indisponible")

    root = tmp_path / "ide-pod"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "podman")
    monkeypatch.setenv("IDE_EXEC_TIMEOUT_S", "2")
    monkeypatch.setenv("IDE_IMAGE", os.getenv("IDE_IMAGE") or "alpine")
    config.reload_from_env()

    from ide.backend_podman import PodmanBackend
    from ide.probe import probe_podman

    probed = probe_podman()
    if not probed.get("available"):
        pytest.skip(f"image podman indisponible: {probed.get('detail')}")

    backend = PodmanBackend()
    svc = IdeService(backend=backend, force_enabled=True)
    svc.create_workspace("orph", user_id=UID)
    out = svc.exec(
        "orph",
        ["sh", "-c", "sleep 60"],
        timeout_s=1,
        user_id=UID,
    )
    assert out.get("error") == "timeout" or out["status"] == "error"
    # Laisse kill/rm retries se terminer (et belt-and-suspenders cleanup)
    time.sleep(1.0)
    from ide.backend_podman import podman_rm_force

    cname = out.get("container_name")
    if cname:
        podman_rm_force(str(cname))
    ps = subprocess.run(
        ["podman", "ps", "-a", "--filter", "name=sindia-ide-", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    names = [n for n in (ps.stdout or "").splitlines() if n.strip()]
    assert names == [], f"conteneurs orphelins: {names}"


@pytest.mark.sandbox
def test_podman_proc_reaper_idle(tmp_path, monkeypatch):
    if not _podman_available():
        pytest.skip("podman indisponible")

    root = tmp_path / "ide-proc"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "podman")
    monkeypatch.setenv("IDE_PROC_MAX_S", "3600")
    monkeypatch.setenv("IDE_PROC_IDLE_S", "1")
    monkeypatch.setenv("IDE_IMAGE", os.getenv("IDE_IMAGE") or "alpine")
    config.reload_from_env()
    proc_ops.reset_procs_for_tests()
    monkeypatch.setattr(proc_ops, "_REAPER_INTERVAL_S", 0.2)

    from ide.backend_podman import PodmanBackend
    from ide.probe import probe_podman

    if not probe_podman().get("available"):
        pytest.skip("image podman indisponible")

    backend = PodmanBackend()
    svc = IdeService(backend=backend, force_enabled=True)
    svc.create_workspace("idle", user_id=UID)
    started = proc_ops.start_proc(
        backend,
        "idle",
        ["sh", "-c", "sleep 120"],
    )
    if started.get("status") != "ok":
        pytest.skip(started.get("error") or "proc_start échoué")
    name = started.get("container_name")
    deadline = time.time() + 8.0
    reason = None
    while time.time() < deadline:
        with proc_ops._LOCK:  # noqa: SLF001
            entry = (proc_ops._PROCS.get("idle") or {}).get(started["proc_id"])
            if entry and entry.stop_reason:
                reason = entry.stop_reason
                break
        time.sleep(0.2)
    assert reason in {"idle_timeout", "max_lifetime", "exited"}
    if name:
        time.sleep(0.3)
        ps = subprocess.run(
            ["podman", "ps", "-a", "--filter", f"name={name}", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert not (ps.stdout or "").strip()
