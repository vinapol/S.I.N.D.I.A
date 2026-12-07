"""#24 — rate limit login + timing égalisé pour comptes inconnus."""

from __future__ import annotations

import pytest

from auth import login_limit
from auth.passwords import hash_password
from auth.users import authenticate


@pytest.fixture(autouse=True)
def _clear_limits():
    login_limit.clear_memory_for_tests()
    yield
    login_limit.clear_memory_for_tests()


def test_login_rate_limit_by_ip(monkeypatch):
    monkeypatch.setenv("AUTH_LOGIN_MAX_PER_IP", "3")
    monkeypatch.setenv("AUTH_LOGIN_MAX_PER_ACCOUNT", "99")
    # Recharger les seuils du module.
    monkeypatch.setattr(login_limit, "_MAX_IP", 3)
    monkeypatch.setattr(login_limit, "_MAX_ACCOUNT", 99)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    for _ in range(3):
        login_limit.record_login_failure("1.2.3.4", "alice")
    ok, reason = login_limit.check_login_allowed("1.2.3.4", "alice")
    assert ok is False and reason == "ip"
    ok2, _ = login_limit.check_login_allowed("9.9.9.9", "alice")
    assert ok2 is True


def test_login_rate_limit_by_account(monkeypatch):
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_ACCOUNT", 2)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    login_limit.record_login_failure("1.1.1.1", "bob")
    login_limit.record_login_failure("2.2.2.2", "bob")
    ok, reason = login_limit.check_login_allowed("3.3.3.3", "bob")
    assert ok is False and reason == "account"


def test_authenticate_unknown_user_runs_dummy_scrypt(monkeypatch):
    monkeypatch.setattr("auth.users.get_user", lambda _uid: None)
    calls = {"n": 0}
    real_verify = __import__("auth.passwords", fromlist=["verify_password"]).verify_password

    def counting(password, stored):
        calls["n"] += 1
        return real_verify(password, stored)

    monkeypatch.setattr("auth.users.verify_password", counting)
    assert authenticate("nobody-xyz", "wrong-password") is None
    assert calls["n"] == 1


def test_authenticate_known_user_still_works(monkeypatch):
    stored = hash_password("correct-horse")
    monkeypatch.setattr(
        "auth.users.get_user",
        lambda uid: {
            "user_id": uid,
            "password_hash": stored,
            "active": True,
            "display_name": uid,
        },
    )

    class FakeConn:
        def execute(self, *a, **k):
            return self

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr("auth.users.get_connection", lambda: FakeConn())
    user = authenticate("moise", "correct-horse")
    assert user and user["user_id"] == "moise"
    assert authenticate("moise", "bad") is None
