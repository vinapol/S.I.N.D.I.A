"""F13 rate-limit login + F14 logout sans DB."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from auth import login_limit
from auth import revoke
from auth.client_ip import client_ip_from_request


@pytest.fixture(autouse=True)
def _clear():
    login_limit.clear_memory_for_tests()
    revoke.clear_memory_for_tests()
    yield
    login_limit.clear_memory_for_tests()
    revoke.clear_memory_for_tests()


def test_f13_client_ip_trusted_proxy_uses_rightmost_xff():
    """Le hop ajouté par le proxy (droite) prime — jamais la valeur client (gauche)."""
    req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-forwarded-for": "203.0.113.9, 10.0.0.1"},
    )
    assert client_ip_from_request(req) == "10.0.0.1"


def test_f13_client_ip_ignores_spoofed_left_xff(monkeypatch):
    monkeypatch.setenv("AUTH_TRUSTED_PROXIES", "127.0.0.1")
    req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-forwarded-for": "198.51.100.66, 203.0.113.50"},
    )
    # Spoof à gauche ignoré ; IP vue/ajoutée par le proxy = droite.
    assert client_ip_from_request(req) == "203.0.113.50"


def test_f13_client_ip_untrusted_ignores_xff(monkeypatch):
    monkeypatch.setenv("AUTH_TRUSTED_PROXIES", "127.0.0.1")
    req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.1"),
        headers={"x-forwarded-for": "203.0.113.9"},
    )
    assert client_ip_from_request(req) == "198.51.100.1"


def test_f13_third_party_cannot_lock_owner_across_ips(monkeypatch):
    """Échecs / backoff depuis une IP ne bloquent pas moise depuis une autre IP."""
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 99)
    monkeypatch.setattr(login_limit, "_COMBO_BACKOFF_BASE_S", 30.0)
    monkeypatch.setattr(login_limit, "_COMBO_BACKOFF_CAP_S", 60.0)
    monkeypatch.setattr(login_limit, "_ACCOUNT_BACKOFF_BASE_S", 30.0)
    monkeypatch.setattr(login_limit, "_ACCOUNT_BACKOFF_CAP_S", 60.0)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    login_limit.record_combo_failure("1.1.1.1", "moise")
    # Même compte, autre IP : pas de lock compte global (anti-DoS owner).
    ok, reason = login_limit.consume_login_attempt("9.9.9.9", "moise")
    assert ok is True and reason is None
    # Ancienne API compte-seul : no-op, ne doit rien bloquer.
    login_limit.record_account_failure("moise")
    assert login_limit.account_backoff_seconds("moise") == 0.0
    ok2, _ = login_limit.consume_login_attempt("8.8.8.8", "moise")
    assert ok2 is True


def test_f13_combo_backoff_same_ip(monkeypatch):
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 99)
    monkeypatch.setattr(login_limit, "_COMBO_BACKOFF_BASE_S", 30.0)
    monkeypatch.setattr(login_limit, "_COMBO_BACKOFF_CAP_S", 60.0)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    login_limit.record_combo_failure("1.1.1.1", "alice")
    ok, reason = login_limit.consume_login_attempt("1.1.1.1", "alice")
    assert ok is False and reason == "backoff"


def test_f13_success_clears_backoff(monkeypatch):
    monkeypatch.setattr(login_limit, "_COMBO_BACKOFF_BASE_S", 30.0)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)
    login_limit.record_combo_failure("1.1.1.1", "alice")
    assert login_limit.combo_backoff_seconds("1.1.1.1", "alice") > 0
    login_limit.clear_login_failures("1.1.1.1", "alice")
    assert login_limit.combo_backoff_seconds("1.1.1.1", "alice") == 0.0


def test_f14_revoke_fallback_file(tmp_path, monkeypatch):
    path = tmp_path / "revoke.json"
    monkeypatch.setenv("AUTH_REVOKE_FILE", str(path))
    revoke.clear_memory_for_tests()

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr("db.get_connection", boom)
    with pytest.raises(revoke.RevokeStoreError):
        revoke.revoke_jti("jti-abc", time_exp := (__import__("time").time() + 3600))
    assert path.is_file()
    # Cache + fichier : toujours révoqué
    assert revoke.is_revoked("jti-abc") is True


def test_f14_logout_clears_cookie_when_db_down(tmp_path, monkeypatch):
    from fastapi import Response

    from api.handlers.auth.auth_logout import auth_logout

    path = tmp_path / "revoke.json"
    monkeypatch.setenv("AUTH_REVOKE_FILE", str(path))
    revoke.clear_memory_for_tests()

    monkeypatch.setattr(
        "auth.middleware.extract_token",
        lambda _r: "raw-token",
    )
    monkeypatch.setattr(
        "auth.tokens.verify_token",
        lambda *_a, **_k: {
            "jti": "jti-logout",
            "exp": __import__("time").time() + 3600,
        },
    )

    def boom_conn():
        raise RuntimeError("db down")

    monkeypatch.setattr("db.get_connection", boom_conn)

    class FakeReq:
        pass

    response = Response()
    out = auth_logout(FakeReq(), response)
    assert out["ok"] is True
    assert out.get("revoke_persisted") is False
    set_cookie = (response.headers.get("set-cookie") or "").lower()
    assert "sindia_session" in set_cookie or any(
        b"sindia_session" in (k + v).lower()
        for k, v in (response.raw_headers or [])
    )
    assert revoke.is_revoked("jti-logout") is True
