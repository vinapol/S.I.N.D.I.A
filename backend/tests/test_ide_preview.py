"""Preview statique : pas de traversal, 401 sans session, CSP."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ide import config
from ide.paths import PathError, set_active_user_id, reset_active_user_id
from ide.preview_ops import PREVIEW_CSP, build_preview, resolve_dist_file
from ide.service import IdeService, reset_ide_service_for_tests
from ide.backend_fake import FakeBackend


class _RecBackend:
    name = "rec"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def exec(self, slug, argv, **kwargs):
        self.calls.append(list(argv))
        return {"status": "ok", "exit_code": 0, "stdout": "", "stderr": ""}


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    config.reload_from_env()
    reset_ide_service_for_tests()
    yield root
    reset_ide_service_for_tests()
    config.reload_from_env()


def test_build_is_npm_run_build_not_dev_server(ide_root):
    backend = _RecBackend()
    token = set_active_user_id("moise")
    try:
        IdeService(backend=FakeBackend(root=ide_root), force_enabled=True).create_workspace(
            "prev", user_id="moise"
        )
        out = build_preview(backend, "prev")
    finally:
        reset_active_user_id(token)
    assert out["status"] == "ok"
    assert out["argv"] == ["npm", "run", "build"]
    assert out["dev_server"] is False
    assert "dev" not in out["argv"]
    assert backend.calls == [["npm", "run", "build"]]


def test_preview_rejects_path_traversal(ide_root):
    token = set_active_user_id("moise")
    try:
        svc = IdeService(backend=FakeBackend(root=ide_root), force_enabled=True)
        svc.create_workspace("prev", user_id="moise")
        svc.write_file("prev", "dist/index.html", "<p>ok</p>", user_id="moise")
        svc.write_file("prev", "secret.txt", "nope", user_id="moise")
        ok = resolve_dist_file("prev", "index.html")
        assert ok.name == "index.html"
        for bad in ("../secret.txt", "dist/../../secret.txt", "..\\secret.txt", "/etc/passwd"):
            with pytest.raises(PathError):
                resolve_dist_file("prev", bad)
    finally:
        reset_active_user_id(token)


def test_preview_401_without_session(ide_root, monkeypatch):
    from auth.middleware import AuthMiddleware
    from auth.revoke import clear_memory_for_tests
    from api.handlers.ide.ide_preview import ide_preview

    monkeypatch.setenv("AUTH_SECRET", "test-only-hmac-secret")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr(
        "auth.users.get_user",
        lambda uid: {
            "user_id": uid,
            "active": True,
            "token_version": 1,
            "display_name": uid,
        },
    )
    clear_memory_for_tests()
    token = set_active_user_id("moise")
    try:
        svc = IdeService(backend=FakeBackend(root=ide_root), force_enabled=True)
        svc.create_workspace("prev", user_id="moise")
        svc.write_file("prev", "dist/index.html", "<p>ok</p>", user_id="moise")
    finally:
        reset_active_user_id(token)

    app = FastAPI()
    app.add_api_route("/ide/preview/{slug}/{path:path}", ide_preview, methods=["GET"])
    app.add_api_route("/ide/preview/{slug}", ide_preview, methods=["GET"])
    app.add_middleware(AuthMiddleware)
    client = TestClient(app)
    denied = client.get("/ide/preview/prev/index.html")
    assert denied.status_code == 401

    from auth.tokens import issue_token
    from auth.config import COOKIE_NAME

    issued = issue_token("moise", ttl_s=60, token_version=1)
    ok = client.get(
        "/ide/preview/prev/index.html",
        cookies={COOKIE_NAME: issued},
    )
    assert ok.status_code == 200, ok.text
    assert b"ok" in ok.content
    assert "default-src 'none'" in (ok.headers.get("content-security-policy") or "")
    assert PREVIEW_CSP in (ok.headers.get("content-security-policy") or "")
