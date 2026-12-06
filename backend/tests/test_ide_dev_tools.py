"""Tests IDE dev-tools — fake backend (tests / diagnostics / git / proc)."""

from __future__ import annotations

import time

import pytest

from ide import config
from ide.backend_fake import FakeBackend
from ide.service import IdeService, reset_ide_service_for_tests
from ide import proc_ops


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("IDE_PROC_MAX", "3")
    monkeypatch.setenv("IDE_PROC_MAX_S", "30")
    monkeypatch.setenv("IDE_PROC_IDLE_S", "30")
    monkeypatch.setenv("IDE_PROC_LOG_BYTES", "8192")
    config.reload_from_env()
    reset_ide_service_for_tests()
    proc_ops.reset_procs_for_tests()
    yield root
    proc_ops.reset_procs_for_tests()
    reset_ide_service_for_tests()
    config.reload_from_env()


@pytest.fixture()
def svc(ide_root):
    backend = FakeBackend(root=ide_root)
    return IdeService(backend=backend, force_enabled=True)


def test_detect_pytest(svc, ide_root):
    svc.create_workspace("pyproj")
    svc.write_file("pyproj", "pytest.ini", "[pytest]\n")
    svc.write_file(
        "pyproj",
        "tests/test_sample.py",
        "def test_ok():\n    assert 1 + 1 == 2\n",
    )
    det = svc.detect_test_runner("pyproj")
    assert det["status"] == "ok"
    assert det.get("detected") is True
    assert det.get("runner") == "pytest"
    assert "pytest" in " ".join(det.get("argv") or [])


def test_diagnostics_empty_ok(svc):
    svc.create_workspace("emptyws")
    out = svc.diagnostics("emptyws")
    assert out["status"] == "ok"
    assert out.get("diagnostics") == [] or out.get("count") == 0


def test_git_init_commit_forbid_remote(svc):
    svc.create_workspace("gitro")
    # identity for commit inside fake sandbox HOME
    svc.exec(
        "gitro",
        ["git", "config", "--global", "user.email", "ide@test.local"],
    )
    svc.exec(
        "gitro",
        ["git", "config", "--global", "user.name", "IDE Test"],
    )

    init = svc.git("gitro", "init")
    assert init["status"] == "ok", init

    svc.write_file("gitro", "README.md", "# hello\n")
    add = svc.exec("gitro", ["git", "add", "README.md"])
    assert add["status"] == "ok", add

    commit = svc.git("gitro", "commit", message="first")
    assert commit["status"] == "ok", commit
    assert commit.get("exit_code") == 0

    st = svc.git("gitro", "status")
    assert st["status"] == "ok"

    # Forbidden remote / push / fetch / pull
    for bad_op, bad_args in (
        ("push", ["origin", "main"]),
        ("fetch", None),
        ("pull", None),
        ("remote", ["add", "origin", "https://example.com/x.git"]),
    ):
        out = svc.git("gitro", bad_op, args=bad_args)
        assert out["status"] == "error", out
        err = (out.get("error") or "").lower()
        assert "interdit" in err or "interdite" in err

    # remote sneaked into args of an allowed op
    banned = svc.git("gitro", "branch", args=["remote", "add", "origin", "x"])
    assert banned["status"] == "error"


def test_proc_start_list_stop_logs(svc):
    svc.create_workspace("procdemo")
    started = svc.proc_start(
        "procdemo",
        [
            "python3",
            "-u",
            "-c",
            "import time,sys; sys.stdout.write('hello-proc\\n'); sys.stdout.flush(); time.sleep(8)",
        ],
    )
    assert started["status"] == "ok", started
    proc_id = started["proc_id"]

    listed = svc.proc_list("procdemo")
    assert listed["status"] == "ok"
    ids = [p["proc_id"] for p in (listed.get("processes") or [])]
    assert proc_id in ids

    # Wait briefly for log output
    deadline = time.time() + 3.0
    logs = {}
    while time.time() < deadline:
        logs = svc.proc_logs("procdemo", proc_id)
        if "hello-proc" in (logs.get("stdout") or ""):
            break
        time.sleep(0.1)
    assert logs.get("status") == "ok"
    assert "hello-proc" in (logs.get("stdout") or "")

    stopped = svc.proc_stop("procdemo", proc_id)
    assert stopped["status"] == "ok"
    assert stopped.get("stopped") is True

    after = svc.proc_list("procdemo")
    alive = [
        p for p in (after.get("processes") or []) if p.get("proc_id") == proc_id and p.get("alive")
    ]
    assert alive == []


def test_proc_max_limit(svc, monkeypatch):
    monkeypatch.setenv("IDE_PROC_MAX", "3")
    config.reload_from_env()
    svc.create_workspace("procmax")

    ids = []
    for i in range(3):
        r = svc.proc_start(
            "procmax",
            ["python3", "-c", "import time; time.sleep(20)"],
        )
        assert r["status"] == "ok", r
        ids.append(r["proc_id"])

    over = svc.proc_start(
        "procmax",
        ["python3", "-c", "import time; time.sleep(20)"],
    )
    assert over["status"] == "error"
    assert "limite" in (over.get("error") or "").lower() or "IDE_PROC_MAX" in (
        over.get("error") or ""
    )

    for pid in ids:
        svc.proc_stop("procmax", pid)
