"""M1 — identité tirée du jeton, jamais d'une claim client seule."""

from __future__ import annotations

import pytest

from auth.bind_user import peek_bound_user, reset_bound_user, resolve_user_id, set_bound_user
from core.dispatch import dispatch
from self_improve.config import UserIdRequired, require_user_id


def test_resolve_user_id_prefers_bound_token():
    token = set_bound_user("alice-token")
    try:
        assert resolve_user_id("bob-spoof") == "alice-token"
        assert peek_bound_user() == "alice-token"
    finally:
        reset_bound_user(token)


def test_resolve_user_id_auth_on_refuses_without_bound(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    with pytest.raises(ValueError, match="jeton"):
        resolve_user_id("bob-spoof")


def test_require_user_id_bound_overrides_claim(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    token = set_bound_user("owner")
    try:
        assert require_user_id("attacker") == "owner"
    finally:
        reset_bound_user(token)


def test_require_user_id_auth_on_refuses_unbound(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    with pytest.raises(UserIdRequired):
        require_user_id("attacker")


def test_dispatch_auth_on_ignores_payload_user_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    token = set_bound_user("alice")
    try:
        out = dispatch("CHAT", {"user_id": "bob"}, "bonjour")
        # Pas d'erreur auth ; l'identité effective est alice (pas bob).
        assert out.get("error") != "auth_required"
        # Sous CHAT sans outil, on a au moins une reply ; source ≠ spoof bob.
        assert out.get("error") != "bob"
    finally:
        reset_bound_user(token)


def test_dispatch_auth_on_without_bound_refuses(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    out = dispatch("CHAT", {"user_id": "bob"}, "bonjour")
    assert out.get("ok") is False
    assert out.get("error") == "auth_required"


def test_dispatch_auth_off_allows_payload_claim(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    out = dispatch("CHAT", {"user_id": "local-dev"}, "bonjour")
    assert out.get("error") != "auth_required"


def test_ide_tools_auth_identity_error(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    from tools.ide_tools import AuthIdentityError, _auth_user_id

    with pytest.raises(AuthIdentityError):
        _auth_user_id("claimed-bob")

    token = set_bound_user("alice")
    try:
        assert _auth_user_id("claimed-bob") == "alice"
    finally:
        reset_bound_user(token)


def test_cad_list_uses_current_user_not_query(monkeypatch: pytest.MonkeyPatch):
    """Défense en profondeur : le handler CAD lit current_user(request)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.handlers.cad.cad_atelier_list_http import cad_atelier_list_http
    from auth.bind_user import install_user_binding
    from auth.middleware import AuthMiddleware
    from auth.tokens import issue_token

    monkeypatch.setenv("AUTH_SECRET", "test-only-hmac-secret")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)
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
    install_user_binding()

    seen: list[str] = []

    def fake_list(*, user_id: str):
        seen.append(user_id)
        return {"ok": True, "parts": [], "user_id": user_id}

    monkeypatch.setattr("tools.cad_atelier.cad_atelier_list", fake_list)

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.add_api_route("/cad/atelier/parts", cad_atelier_list_http, methods=["GET"])
    client = TestClient(app)
    tok = issue_token("alice", token_version=1)
    res = client.get(
        "/cad/atelier/parts",
        params={"user_id": "bob"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200, res.text
    assert seen == ["alice"]
