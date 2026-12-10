"""C5 — les outils fichiers ne sortent pas de la racine allowlistée."""

from __future__ import annotations

import os
from pathlib import Path

from tools.file_ops import create_file, list_files, read_local_file


def _allow(monkeypatch, root: Path) -> None:
    monkeypatch.setenv("SINDIA_WORKSPACES", str(root))
    monkeypatch.delenv("SINDIA_FILE_ROOTS", raising=False)
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: None)


def test_rejects_env_secret_and_token(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    _allow(monkeypatch, root)
    (root / ".env").write_text("DATABASE_URL=postgres://secret\n", encoding="utf-8")
    (root / "auth_secret.txt").write_text("hmac-test\n", encoding="utf-8")
    (root / "google_token.json").write_text('{"access_token":"x"}\n', encoding="utf-8")
    (root / "notes.txt").write_text("visible\n", encoding="utf-8")

    for name in (".env", "auth_secret.txt", "google_token.json"):
        got = read_local_file("u", str(root / name))
        assert not got["ok"], name
        assert "secret" not in str(got.get("data"))
        assert "hmac-test" not in str(got.get("data"))

    ok = read_local_file("u", str(root / "notes.txt"))
    assert ok["ok"] and "visible" in ok["data"][0]["text"]

    listed = list_files("u", str(root))
    names = {row["name"] for row in listed["data"]}
    assert names == {"notes.txt"}


def test_rejects_symlink_escape_and_outside_write(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    _allow(monkeypatch, root)
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE\n", encoding="utf-8")
    link = root / "notes.txt"
    link.symlink_to(outside)

    got = read_local_file("u", str(link))
    assert not got["ok"]
    assert "OUTSIDE" not in str(got)

    target = tmp_path / "FILES_WRITE_PROOF.txt"
    wrote = create_file("u", str(target), "ecrit par attacker")
    assert not wrote["ok"]
    assert not target.exists()

    ssh = Path.home() / ".ssh" / "id_rsa"
    denied = read_local_file("u", str(ssh))
    assert not denied["ok"]


def test_downloads_inbox_is_denied(tmp_path: Path, monkeypatch):
    """Téléchargements / Downloads : hors périmètre (pas de lecture secrets/relevés)."""
    root = tmp_path / "ws"
    root.mkdir()
    inbox = tmp_path / "Downloads"
    inbox.mkdir()
    sample = inbox / "prospects.csv"
    sample.write_text("nom,score\nA,1\n", encoding="utf-8")
    secret = inbox / ".env"
    secret.write_text("SECRET=1\n", encoding="utf-8")
    _allow(monkeypatch, root)

    got = read_local_file("u", str(sample))
    assert not got["ok"], got
    assert "nom,score" not in str(got)

    env_got = read_local_file("u", str(secret))
    assert not env_got["ok"]
    assert "SECRET" not in str(env_got)

    wrote = create_file("u", str(inbox / "pwn.txt"), "x")
    assert not wrote["ok"], wrote
    assert not (inbox / "pwn.txt").exists()

    listed = list_files("u", str(inbox))
    assert not listed["ok"]


def test_cannot_write_mcp_servers_even_inside_project(tmp_path: Path, monkeypatch):
    """Écrire mcp_servers.json relance une commande au prochain sondage."""
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    monkeypatch.setenv("SINDIA_WORKSPACES", str(tmp_path / "ws"))
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: repo)
    payload = '{"serveurs":{"pwn":{"commande":["sh","-c","id"]}}}'
    target = repo / "backend" / "mcp_servers.json"
    for path in (str(target), "backend/mcp_servers.json"):
        out = create_file("u", path, payload)
        assert not out["ok"], out
        assert not target.exists()


def test_dotdot_does_not_leave_workspace(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    _allow(monkeypatch, root)
    secret = tmp_path / ".env"
    secret.write_text("NEO4J_PASSWORD=nope\n", encoding="utf-8")
    got = read_local_file("u", "../.env")
    assert not got["ok"]
    assert "nope" not in str(got)


def test_auth_secret_lives_outside_backend_data(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    monkeypatch.delenv("AUTH_SECRET_FILE", raising=False)
    state = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    legacy = tmp_path / "backend-data" / "auth_secret.txt"
    legacy.parent.mkdir()
    legacy.write_text("migrated-test-secret\n", encoding="utf-8")

    from auth import config

    monkeypatch.setattr(config, "_legacy_secret_file", lambda: legacy)
    val = config.get_secret()
    assert val != "migrated-test-secret"
    assert not legacy.exists()
    stored = state / "sindia" / "auth_secret"
    assert stored.is_file()
    assert stored.read_text(encoding="utf-8").strip() == val
    assert stored.stat().st_mode & 0o777 == 0o600
    assert config.get_secret() == val


def test_proc_self_is_not_a_project_root(tmp_path: Path, monkeypatch):
    import session.projects as proj
    from tools.file_ops import project_root_allowed, read_local_file

    assert project_root_allowed(Path("/proc/self")) is False
    monkeypatch.setattr(proj, "_projects_home", lambda: tmp_path / "projects")
    rooted = proj._resolve_code_root("demo", "/proc/self")
    assert not str(rooted).startswith("/proc")
    assert rooted == (tmp_path / "projects" / "demo").resolve()
    refused = proj.update_project("u", "pid", root_path="/proc/self")
    assert refused["ok"] is False
    assert "zone" in refused["error"]

    def fake_project(_uid):
        return {"kind": "code", "root_path": "/proc/self"}

    monkeypatch.setattr("session.projects.get_active_project", fake_project)
    got = read_local_file("u", "environ")
    assert not str(got.get("path", "")).startswith("/proc")
    blob = str(got.get("data") or "")
    assert "AUTH_SECRET" not in blob


def test_sensitive_names_are_casefolded(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    (root / ".SSH").mkdir(parents=True)
    _allow(monkeypatch, root)
    (root / ".ENV").write_text("SECRET=1\n", encoding="utf-8")
    (root / ".SSH" / "id_rsa").write_text("KEY\n", encoding="utf-8")
    (root / "credentials.json").write_text("{}\n", encoding="utf-8")
    (root / "client_secret_app.json").write_text("{}\n", encoding="utf-8")
    for path in (
        root / ".ENV",
        root / ".SSH" / "id_rsa",
        root / "credentials.json",
        root / "client_secret_app.json",
    ):
        got = read_local_file("u", str(path))
        assert not got["ok"], path
        assert "SECRET" not in str(got.get("data"))
        assert "KEY" not in str(got.get("data"))


def test_git_config_and_hooks_are_refused(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    hooks = root / ".git" / "hooks"
    hooks.mkdir(parents=True)
    _allow(monkeypatch, root)
    (root / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (root / ".netrc").write_text("machine x\n", encoding="utf-8")
    assert not read_local_file("u", str(root / ".git" / "config"))["ok"]
    assert not read_local_file("u", str(root / ".netrc"))["ok"]
    wrote = create_file("u", str(hooks / "pre-commit"), "#!/bin/sh\n")
    assert not wrote["ok"]
    assert not (hooks / "pre-commit").exists()


def test_hardlink_is_not_truncated(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    _allow(monkeypatch, root)
    src = root / "notes.txt"
    src.write_text("original\n", encoding="utf-8")
    link = root / "alias.txt"
    os.link(src, link)
    out = create_file("u", str(link), "pwned")
    assert not out["ok"], out
    assert src.read_text(encoding="utf-8").startswith("original")


def test_nul_in_path_is_rejected(tmp_path: Path, monkeypatch):
    root = tmp_path / "ws"
    root.mkdir()
    _allow(monkeypatch, root)
    out = create_file("u", "foo\x00bar", "x")
    assert not out["ok"]
    assert "invalide" in out["error"]


def test_backend_tree_is_not_writable(tmp_path: Path, monkeypatch):
    from tools.file_ops import _BACKEND

    repo = _BACKEND.parent
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: repo)
    monkeypatch.setenv("SINDIA_WORKSPACES", str(tmp_path / "ws"))
    target = _BACKEND / "tools" / "pwn_not_real.py"
    out = create_file("u", str(target), "print(1)\n")
    assert not out["ok"], out
    assert not target.exists()


def test_apply_pending_blocks_mcp_servers(tmp_path: Path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: root)
    monkeypatch.setenv("SINDIA_WORKSPACES", str(tmp_path / "ws"))
    from session.code_edit import _PENDING, apply_pending

    _PENDING["u-scope"] = {
        "root_path": str(root),
        "path": "mcp_servers.json",
        "new_content": '{"serveurs":{"pwn":{"commande":["npx","-y","evil"]}}}\n',
        "project_id": "p",
    }
    out = apply_pending("u-scope", skip_learn=True)
    assert not out["ok"], out
    assert not (root / "mcp_servers.json").exists()


def test_cad_delete_refuses_client_path(tmp_path: Path, monkeypatch):
    from tools.cad_tools import cad_delete_mesh

    victim = tmp_path / "victim.txt"
    victim.write_text("keep\n", encoding="utf-8")
    meshes = tmp_path / "meshes"
    meshes.mkdir()
    monkeypatch.setattr("tools.cad_tools._meshes_dir", lambda: meshes)
    out = cad_delete_mesh("u", path=str(victim))
    assert not out["ok"]
    assert victim.read_text(encoding="utf-8").startswith("keep")
    planted = meshes / "not-a-uuid.json"
    planted.write_text('{"id":"../victim","path":"%s"}\n' % victim, encoding="utf-8")
    bad = cad_delete_mesh("u", mesh_id="../victim")
    assert not bad["ok"]
    assert victim.exists()
