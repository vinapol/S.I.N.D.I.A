"""F3/F4/F16/F20–F22 — durcissements IDE faibles."""

from __future__ import annotations

from pathlib import Path

from ide import diagnostics as diag
from ide import git_ops
from ide import probe
from ide.backend_fake import FakeBackend
from ide.types import error_result


def test_f3_git_rejects_unknown_flag():
    be = FakeBackend()
    out = git_ops.git_op(be, "ws", "status", args=["--exec=evil"])
    assert out.get("status") != "ok" or out.get("code") == "git_arg_forbidden"
    assert out.get("code") == "git_arg_forbidden" or "refusé" in str(
        out.get("error") or ""
    )


def test_f3_git_safe_prefix_no_hooks():
    argv = git_ops._build_argv("diff", extra=[], message=None)
    assert argv is not None
    assert "core.hooksPath=/dev/null" in argv
    assert "--no-ext-diff" in argv
    assert "--no-textconv" in argv


def test_f3_git_commit_no_verify():
    argv = git_ops._build_argv("commit", extra=[], message="ok")
    assert argv is not None
    assert "--no-verify" in argv


def test_f4_relativize_and_truncate():
    ws = Path("/tmp/fake-ws-sindia")
    rel = diag._relativize_path(str(ws / "src" / "App.tsx"), ws)
    assert rel == "src/App.tsx" or rel.endswith("App.tsx")
    assert diag._relativize_path("/ws/src/x.ts", ws) == "src/x.ts"
    assert "/" not in diag._relativize_path("/etc/passwd", ws) or diag._relativize_path(
        "/etc/passwd", ws
    ) == "passwd"
    long = "x" * 500
    assert len(diag._truncate_msg(long)) <= 240
    items = diag._parse_output(
        "tsc",
        stdout=f"{ws}/src/a.ts:1:1: error TS1: boom",
        stderr="",
        exit_code=1,
        ws=ws,
    )
    assert items
    assert items[0]["untrusted"] is True
    assert not str(items[0]["file"]).startswith("/")


def test_f20_probe_cache(monkeypatch):
    probe.clear_probe_cache_for_tests()
    calls = {"n": 0}

    def fake_uncached():
        calls["n"] += 1
        return {"selected": "disabled", "n": calls["n"]}

    monkeypatch.setattr(probe, "_probe_all_uncached", fake_uncached)
    a = probe.probe_all()
    b = probe.probe_all()
    assert a == b
    assert calls["n"] == 1
    c = probe.probe_all(force=True)
    assert calls["n"] == 2
    assert c["n"] == 2
    probe.clear_probe_cache_for_tests()


def test_f16_bwrap_keeps_nproc_in_preexec():
    """Anti fork-bomb : RLIMIT_NPROC doit rester même avec cgroup best-effort."""
    import inspect

    from ide import backend_bwrap as bw

    src = inspect.getsource(bw._preexec_limits)
    assert "RLIMIT_NPROC" in src
    assert "RLIMIT_AS" in src
    assert "IDE_PIDS" in src


def test_f21_chown_does_not_follow_symlinks(tmp_path, monkeypatch):
    """os.chown suivrait un symlink hors workspace ; lchown / skip requis."""
    from ide import paths as paths_mod

    monkeypatch.setattr(paths_mod.config, "SINDIA_IDE_ROOT", str(tmp_path))
    outside = tmp_path / "outside-secret"
    outside.write_text("keep-owner", encoding="utf-8")
    before = outside.stat()

    ws = tmp_path / "ws" / "u1" / "demo"
    ws.mkdir(parents=True)
    (ws / ".ide_owner").write_text("u1", encoding="utf-8")
    # .home pointe hors workspace — ne doit PAS chown la cible.
    (ws / ".home").symlink_to(outside)

    paths_mod._chown_workspace_for_ide(ws)

    after = outside.stat()
    assert (after.st_uid, after.st_gid) == (before.st_uid, before.st_gid)
    assert (ws / ".home").is_symlink()
    assert not (ws / ".ide_owner").is_symlink()
    assert ws.is_dir() and not ws.is_symlink()


def test_containerfile_ignore_scripts():
    text = Path(__file__).resolve().parents[1].joinpath(
        "ide/image/Containerfile"
    ).read_text(encoding="utf-8")
    assert "npm install -g --ignore-scripts" in text
