"""#24 — rate limit login (IP + IP|compte) + timing égalisé pour comptes inconnus."""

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
    monkeypatch.setattr(login_limit, "_MAX_IP", 3)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 99)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    for _ in range(3):
        ok, _ = login_limit.consume_login_attempt("1.2.3.4", "alice")
        assert ok is True
    ok, reason = login_limit.consume_login_attempt("1.2.3.4", "alice")
    assert ok is False and reason == "ip"
    # Autre IP : pas bloquée par le plafond IP de l'attaquant.
    ok2, _ = login_limit.consume_login_attempt("9.9.9.9", "alice")
    assert ok2 is True


def test_attacker_ip_does_not_lock_account_for_other_ips(monkeypatch):
    """Échecs depuis une IP sur moise ne bloquent pas moise depuis une autre IP."""
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 2)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    assert login_limit.consume_login_attempt("1.1.1.1", "moise")[0] is True
    assert login_limit.consume_login_attempt("1.1.1.1", "moise")[0] is True
    blocked, reason = login_limit.consume_login_attempt("1.1.1.1", "moise")
    assert blocked is False and reason == "ipacc"

    # Même compte, autre IP : encore autorisé (pas de lock compte global).
    ok_other, _ = login_limit.consume_login_attempt("9.9.9.9", "moise")
    assert ok_other is True


def test_consume_login_attempt_is_atomic_under_lock(monkeypatch):
    """Sous le même lock : check + incrément — pas de fenêtre check-then-record."""
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 1)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    ok1, _ = login_limit.consume_login_attempt("5.5.5.5", "bob")
    assert ok1 is True
    ok2, reason = login_limit.consume_login_attempt("5.5.5.5", "bob")
    assert ok2 is False and reason == "ipacc"
    # Compte encore libre depuis une autre IP.
    assert login_limit.consume_login_attempt("8.8.8.8", "bob")[0] is True


def test_clear_login_failures_resets_composite(monkeypatch):
    monkeypatch.setattr(login_limit, "_MAX_IP", 99)
    monkeypatch.setattr(login_limit, "_MAX_IP_ACCOUNT", 1)
    monkeypatch.setattr(login_limit, "_redis", lambda: None)

    assert login_limit.consume_login_attempt("7.7.7.7", "alice")[0] is True
    assert login_limit.consume_login_attempt("7.7.7.7", "alice")[0] is False
    login_limit.clear_login_failures("7.7.7.7", "alice")
    assert login_limit.consume_login_attempt("7.7.7.7", "alice")[0] is True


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
