"""C5 — les outils fichiers ne sortent pas de la racine allowlistée."""

from __future__ import annotations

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
    assert val == "migrated-test-secret"
    assert not legacy.exists()
    stored = state / "sindia" / "auth_secret"
    assert stored.is_file()
    assert stored.read_text(encoding="utf-8").strip() == val
    assert "backend" not in stored.parts or stored != legacy
    assert config.get_secret() == val
