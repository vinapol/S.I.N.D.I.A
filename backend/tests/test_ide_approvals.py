"""Tests file d'approbation IDE (HITL) — hash, TTL, CSRF, IDOR."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from ide import approvals, config
from ide.backend_fake import FakeBackend
from ide.service import IdeService, reset_ide_service_for_tests
from tools import ide_tools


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
    monkeypatch.setenv("IDE_HITL_SCOPE", "all")
    monkeypatch.setenv("IDE_OUTPUT_MAX_BYTES", "65536")
    # .env local a AUTH_ENABLED=1 : forcer off pour les outils hors requête HTTP.
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    config.reload_from_env()
    approvals.set_queue_backend("memory")
    approvals.clear_approvals()
    reset_ide_service_for_tests()
    yield root
    approvals.clear_approvals()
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


def test_approved_kwarg_still_needs_hitl(svc, ide_root):
    """``approved=True`` injecté par le LLM ne contourne pas le gate."""
    ide_tools.ide_workspace_create("moise", slug="hitl1")
    out = ide_tools.ide_fs_write(
        "moise",
        slug="hitl1",
        path="hello.py",
        content="print(1)",
        **{"approved": True, "hitl_bypass": True},
    )
    assert out["status"] == "needs_hitl"
    assert out.get("approval_id")
    assert out.get("hitl_pending") is True


def test_altered_args_hash_refused_on_accept(svc, ide_root):
    queued = approvals.enqueue(
        "moise",
        "ide_fs_write",
        slug="ws",
        args={"path": "a.txt", "content": "safe"},
    )
    aid = queued["id"]
    entry = approvals._pending[aid]  # noqa: SLF001
    # Altère les args stockés sans recalculer le hash.
    entry["args_json"] = {"path": "a.txt", "content": "MALICIOUS"}
    decided = approvals.decide_approval("moise", aid, accept=True)
    assert decided["ok"] is False
    assert "hash" in (decided.get("error") or "").lower()
    assert approvals._pending[aid]["statut"] == "pending"  # noqa: SLF001
    assert entry["statut"] == "pending"


def test_second_accept_already_decided(svc, ide_root):
    ide_tools.ide_workspace_create("moise", slug="once")
    blocked = ide_tools.ide_fs_write(
        "moise", slug="once", path="x.txt", content="one"
    )
    aid = blocked["approval_id"]
    first = approvals.decide_approval("moise", aid, accept=True)
    assert first["ok"] is True
    assert first["statut"] == "accepted"
    second = approvals.decide_approval("moise", aid, accept=True)
    assert second["ok"] is False
    assert "déjà" in (second.get("error") or "").lower()


def test_expired_refused(svc, ide_root):
    queued = approvals.enqueue(
        "moise",
        "ide_export_patch",
        slug="exp",
        args={"paths": ["a.py"]},
    )
    aid = queued["id"]
    entry = approvals._pending[aid]  # noqa: SLF001
    entry["expires_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=1)
    ).isoformat()
    decided = approvals.decide_approval("moise", aid, accept=True)
    assert decided["ok"] is False
    assert "expir" in (decided.get("error") or "").lower()
    assert decided.get("statut") == "expired"


def test_other_user_gets_404(svc, ide_root):
    queued = approvals.enqueue(
        "alice",
        "ide_workspace_delete",
        slug="secret",
        args={"slug": "secret"},
    )
    out = approvals.decide_approval("bob", queued["id"], accept=True)
    assert out["ok"] is False
    assert out.get("http_status") == 404

    from fastapi import HTTPException
    from auth.bind_user import reset_bound_user, set_bound_user
    from api.handlers.ide import ide_approvals as handlers

    # Identité = jeton (bob) — pas le query user_id.
    tok = set_bound_user("bob")
    try:
        with pytest.raises(HTTPException) as exc:
            handlers.ide_approvals_accept(queued["id"], user_id="alice")
        assert exc.value.status_code == 404
    finally:
        reset_bound_user(tok)


def test_csrf_cookie_only_post_403(monkeypatch, ide_root):
    """POST cookie sans ``X-SINDIA-Request`` → 403 (middleware)."""
    from auth.config import COOKIE_NAME
    from auth.middleware import AuthMiddleware
    from auth.tokens import issue_token
    from api.handlers.ide.ide_approvals import ide_approvals_accept

    secret = "test-only-hmac-secret-ide-approvals"
    monkeypatch.setenv("AUTH_SECRET", secret)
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
    from auth.revoke import clear_memory_for_tests

    clear_memory_for_tests()
    token = issue_token("moise", ttl_s=120, token_version=1)

    approvals.enqueue(
        "moise",
        "ide_fs_write",
        slug="csrf",
        args={"path": "a.txt", "content": "x"},
    )
    listed = approvals.list_approvals("moise")
    aid = listed["data"][0]["id"]

    app = FastAPI()
    app.add_api_route(
        "/ide/approvals/{approval_id}/accept",
        ide_approvals_accept,
        methods=["POST"],
    )
    app.add_middleware(AuthMiddleware)
    client = TestClient(app)
    denied = client.post(
        f"/ide/approvals/{aid}/accept",
        cookies={COOKIE_NAME: token},
    )
    assert denied.status_code == 403


def test_ide_disabled_returns_503_or_ok_false(monkeypatch, ide_root):
    monkeypatch.setenv("IDE_ENABLED", "0")
    config.reload_from_env()
    from fastapi import HTTPException

    from api.handlers.ide import ide_approvals as handlers

    with pytest.raises(HTTPException) as exc:
        handlers.ide_approvals_list(user_id="moise")
    assert exc.value.status_code == 503

    with pytest.raises(HTTPException) as exc2:
        handlers.ide_approvals_accept("nope", user_id="moise")
    assert exc2.value.status_code == 503

    # Couche exécution : IdeService refuse aussi
    monkeypatch.setenv("IDE_ENABLED", "1")
    config.reload_from_env()
    queued = approvals.enqueue(
        "moise", "ide_exec", slug="d", args={"argv": ["true"]}
    )
    monkeypatch.setenv("IDE_ENABLED", "0")
    config.reload_from_env()
    reset_ide_service_for_tests()
    out = approvals.decide_approval("moise", queued["id"], accept=True)
    result = out.get("result") if isinstance(out.get("result"), dict) else out
    assert out.get("ok") is False or (
        isinstance(result, dict)
        and (
            result.get("ok") is False
            or "désactivé" in str(result.get("error") or "").lower()
        )
    )


def test_sensitive_scope_always_gates_write_exec_proc(svc, ide_root, monkeypatch):
    """Même isolement OK : write/exec/proc_start/patch restent gatés (Ultron)."""
    monkeypatch.setenv("IDE_HITL_SCOPE", "sensitive")
    config.reload_from_env()
    monkeypatch.setattr(approvals, "isolation_confirmed", lambda: True)
    ide_tools.ide_workspace_create("moise", slug="sens")
    written = ide_tools.ide_fs_write(
        "moise", slug="sens", path="ok.txt", content="needs-popup"
    )
    assert written["status"] == "needs_hitl"
    assert written.get("approval_id")
    export = ide_tools.ide_export_patch("moise", slug="sens", paths=["ok.txt"])
    assert export["status"] == "needs_hitl"
    assert export.get("approval_id")
    # Patch figé + content_hash dans les args de la file
    listed = approvals.list_approvals("moise")
    export_entry = next(e for e in listed["data"] if e["op"] == "ide_export_patch")
    assert "content_hash" in (export_entry.get("args") or {})
    assert "patch" in (export_entry.get("args") or {})
    assert "content" in (export_entry.get("summary") or "") or "patch" in (
        export_entry.get("summary") or ""
    )


def test_proc_start_always_needs_hitl_in_sensitive(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_HITL_SCOPE", "sensitive")
    config.reload_from_env()
    monkeypatch.setattr(approvals, "isolation_confirmed", lambda: True)
    ide_tools.ide_workspace_create("moise", slug="proc")
    plain = ide_tools.ide_proc_start(
        "moise", slug="proc", argv=["sleep", "1"]
    )
    assert plain["status"] == "needs_hitl"
    assert plain.get("approval_id")
    gated = ide_tools.ide_proc_start(
        "moise",
        slug="proc",
        argv=["python", "-m", "http.server"],
        publish="8080:8080",
    )
    assert gated["status"] == "needs_hitl"
    assert gated.get("approval_id")


def test_summary_includes_full_args(svc, ide_root):
    queued = approvals.enqueue(
        "moise",
        "ide_fs_write",
        slug="full",
        args={
            "path": "a.txt",
            "content": "line1\nline2\n" + ("x" * 100),
            "cwd": ".",
        },
    )
    assert "content :" in queued["summary"]
    assert "line1" in queued["summary"]
    assert "path : a.txt" in queued["summary"] or "Fichier" in queued["summary"]


def test_decide_claim_is_one_shot(svc, ide_root):
    """Deux accepts concurrents : un seul exécute (statut running/accepted)."""
    ide_tools.ide_workspace_create("moise", slug="once2")
    blocked = ide_tools.ide_fs_write(
        "moise", slug="once2", path="x.txt", content="one"
    )
    aid = blocked["approval_id"]
    first = approvals.decide_approval("moise", aid, accept=True)
    assert first["ok"] is True
    second = approvals.decide_approval("moise", aid, accept=True)
    assert second["ok"] is False


def test_handler_requires_token_identity(ide_root, monkeypatch):
    """Sans jeton lié et auth active → 401 (query user_id ignoré)."""
    from fastapi import HTTPException
    from api.handlers.ide import ide_approvals as handlers

    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    with pytest.raises(HTTPException) as exc:
        handlers.ide_approvals_list(user_id="spoof")
    assert exc.value.status_code == 401

    from auth.bind_user import reset_bound_user, set_bound_user

    tok = set_bound_user("moise")
    try:
        out = handlers.ide_approvals_list(user_id="other")
    finally:
        reset_bound_user(tok)
    assert out.get("ok") is True
    assert out.get("user_id") == "moise"
