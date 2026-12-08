"""Preview statique : pas de traversal, 401, CSP sandbox, identité jeton."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ide import config
from ide.backend_fake import FakeBackend
from ide.paths import PathError, reset_active_user_id, set_active_user_id
from ide.preview_ops import (
    PREVIEW_CSP,
    PREVIEW_ISOLATION_HEADERS,
    build_preview,
    resolve_dist_file,
)
from ide.service import IdeService, reset_ide_service_for_tests


class _RecBackend:
    name = "rec"

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict]] = []

    def exec(self, slug, argv, **kwargs):
        self.calls.append((list(argv), dict(kwargs)))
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
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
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
        out = build_preview(backend, "prev", approved=True)
    finally:
        reset_active_user_id(token)
    assert out["status"] == "ok"
    assert out["argv"] == ["npm", "run", "build"]
    assert out["dev_server"] is False
    assert out["network"] == "none"
    assert "dev" not in out["argv"]
    assert backend.calls[0][0] == ["npm", "run", "build"]
    assert backend.calls[0][1].get("network") == "none"


def test_build_hitl_required(ide_root, monkeypatch):
    monkeypatch.setenv("IDE_REQUIRE_HITL", "1")
    config.reload_from_env()
    backend = _RecBackend()
    token = set_active_user_id("moise")
    try:
        IdeService(backend=FakeBackend(root=ide_root), force_enabled=True).create_workspace(
            "hitl", user_id="moise"
        )
        pending = build_preview(backend, "hitl", user_id="moise")
        assert pending["status"] == "needs_hitl"
        assert backend.calls == []
        from ide.preview_ops import approve_preview_build, execute_approved_preview_build

        approved = approve_preview_build(pending["proposal_id"], user_id="moise")
        done = execute_approved_preview_build(
            backend, "hitl", approved["approval_token"], user_id="moise"
        )
    finally:
        reset_active_user_id(token)
    assert done["status"] == "ok"
    assert done["network"] == "none"
    assert backend.calls[0][1].get("network") == "none"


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


def test_preview_rejects_dist_symlink(ide_root):
    token = set_active_user_id("moise")
    try:
        svc = IdeService(backend=FakeBackend(root=ide_root), force_enabled=True)
        svc.create_workspace("sym", user_id="moise")
        svc.write_file("sym", "elsewhere/index.html", "<p>x</p>", user_id="moise")
        ws = ide_root / "ws" / "moise" / "sym"
        (ws / "dist").symlink_to(ws / "elsewhere")
        with pytest.raises(PathError, match="symlink"):
            resolve_dist_file("sym", "index.html")
    finally:
        reset_active_user_id(token)


def test_preview_rejects_file_symlink(ide_root):
    token = set_active_user_id("moise")
    try:
        svc = IdeService(backend=FakeBackend(root=ide_root), force_enabled=True)
        svc.create_workspace("fsym", user_id="moise")
        svc.write_file("fsym", "secret.txt", "nope", user_id="moise")
        svc.write_file("fsym", "dist/keep.txt", "x", user_id="moise")
        ws = ide_root / "ws" / "moise" / "fsym"
        target = ws / "dist" / "index.html"
        if target.exists() or target.is_symlink():
            target.unlink()
        target.symlink_to(ws / "secret.txt")
        with pytest.raises(PathError):
            resolve_dist_file("fsym", "index.html")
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

    # Query user_id ne doit PAS contourner l'auth
    spoof = client.get("/ide/preview/prev/index.html?user_id=moise")
    assert spoof.status_code == 401

    from auth.config import COOKIE_NAME
    from auth.tokens import issue_token

    issued = issue_token("moise", ttl_s=60, token_version=1)
    ok = client.get(
        "/ide/preview/prev/index.html",
        cookies={COOKIE_NAME: issued},
    )
    assert ok.status_code == 200, ok.text
    assert b"ok" in ok.content
    csp = ok.headers.get("content-security-policy") or ""
    assert "sandbox" in csp
    assert "allow-scripts" in csp
    assert "allow-same-origin" not in csp
    assert PREVIEW_CSP in csp
    assert ok.headers.get("cross-origin-opener-policy") == "same-origin"
    assert ok.headers.get("cross-origin-resource-policy") == "same-origin"


def test_preview_identity_from_token_not_query(ide_root, monkeypatch):
    """Alice authentifiée ne lit pas le dist de Bob via ?user_id=bob."""
    from auth.bind_user import reset_bound_user, set_bound_user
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

    for uid, body in (("alice", "<p>alice</p>"), ("bob", "<p>bob-secret</p>")):
        t = set_active_user_id(uid)
        try:
            svc = IdeService(backend=FakeBackend(root=ide_root), force_enabled=True)
            svc.create_workspace("shared", user_id=uid)
            svc.write_file("shared", "dist/index.html", body, user_id=uid)
        finally:
            reset_active_user_id(t)

    app = FastAPI()
    app.add_api_route("/ide/preview/{slug}/{path:path}", ide_preview, methods=["GET"])
    app.add_middleware(AuthMiddleware)
    client = TestClient(app)

    from auth.config import COOKIE_NAME
    from auth.tokens import issue_token

    alice_tok = issue_token("alice", ttl_s=60, token_version=1)
    res = client.get(
        "/ide/preview/shared/index.html?user_id=bob",
        cookies={COOKIE_NAME: alice_tok},
    )
    assert res.status_code == 200
    assert b"alice" in res.content
    assert b"bob-secret" not in res.content


def test_preview_disabled_ide_503(ide_root, monkeypatch):
    from auth.bind_user import reset_bound_user, set_bound_user
    from api.handlers.ide.ide_preview import ide_preview

    monkeypatch.setenv("IDE_ENABLED", "0")
    config.reload_from_env()
    app = FastAPI()
    app.add_api_route("/ide/preview/{slug}", ide_preview, methods=["GET"])
    client = TestClient(app, raise_server_exceptions=False)
    bound = set_bound_user("moise")
    try:
        res = client.get("/ide/preview/prev")
    finally:
        reset_bound_user(bound)
    assert res.status_code == 503


def test_preview_invalid_slug_400(ide_root, monkeypatch):
    from auth.bind_user import reset_bound_user, set_bound_user
    from api.handlers.ide.ide_preview import ide_preview

    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    app = FastAPI()
    app.add_api_route("/ide/preview/{slug}/{path:path}", ide_preview, methods=["GET"])
    client = TestClient(app, raise_server_exceptions=False)
    bound = set_bound_user("moise")
    try:
        res = client.get("/ide/preview/../etc/index.html")
    finally:
        reset_bound_user(bound)
    assert res.status_code in (400, 404, 422)


def test_csp_has_sandbox_isolation():
    assert "sandbox allow-scripts" in PREVIEW_CSP
    assert "allow-same-origin" not in PREVIEW_CSP
    assert PREVIEW_ISOLATION_HEADERS["Cross-Origin-Opener-Policy"] == "same-origin"
