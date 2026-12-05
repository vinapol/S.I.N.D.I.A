"""Garde démarrage — bind hors loopback + secrets d'exemple."""

from __future__ import annotations

import pytest

from app.startup_guard import (
    SAMPLE_BOOTSTRAP_PASSWORD,
    check_startup_security,
    detect_default_credentials,
    is_loopback_host,
)


def test_loopback_hosts():
    assert is_loopback_host(None)
    assert is_loopback_host("")
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("localhost")
    assert is_loopback_host("::1")
    assert not is_loopback_host("0.0.0.0")
    assert not is_loopback_host("192.168.1.16")


def test_detect_sample_and_default_creds(monkeypatch):
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", SAMPLE_BOOTSTRAP_PASSWORD)
    monkeypatch.setenv("NEO4J_PASSWORD", "sindia")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://sindia:sindia@127.0.0.1:5433/sindia"
    )
    flags = detect_default_credentials()
    assert flags["bootstrap_sample"] is True
    assert flags["neo4j_default"] is True
    assert flags["postgres_default"] is True


def test_auth_disabled_on_loopback_ok(monkeypatch):
    """Suite de tests : AUTH_ENABLED=0, pas de SINDIA_HOST → loopback."""
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.delenv("SINDIA_HOST", raising=False)
    monkeypatch.delenv("BACKEND_HOST", raising=False)
    monkeypatch.delenv("AUTH_BOOTSTRAP_PASSWORD", raising=False)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    warnings = check_startup_security()
    assert warnings == []


def test_auth_disabled_on_lan_refused(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.delenv("SINDIA_ALLOW_INSECURE", raising=False)
    with pytest.raises(RuntimeError, match="AUTH_ENABLED=0"):
        check_startup_security(host="0.0.0.0")


def test_auth_disabled_on_lan_allowed_with_flag(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setenv("SINDIA_ALLOW_INSECURE", "1")
    warnings = check_startup_security(host="0.0.0.0")
    assert any("SINDIA_ALLOW_INSECURE" in w for w in warnings)


def test_sample_bootstrap_on_lan_refused(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", SAMPLE_BOOTSTRAP_PASSWORD)
    monkeypatch.delenv("SINDIA_ALLOW_INSECURE", raising=False)
    with pytest.raises(RuntimeError, match="AUTH_BOOTSTRAP_PASSWORD"):
        check_startup_security(host="0.0.0.0")


def test_sample_bootstrap_on_loopback_warns(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", SAMPLE_BOOTSTRAP_PASSWORD)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    warnings = check_startup_security(host="127.0.0.1")
    assert any("change-me-now" in w for w in warnings)


def test_strong_bootstrap_on_lan_ok(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", "un-vrai-secret-local")
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("SINDIA_ALLOW_INSECURE", raising=False)
    warnings = check_startup_security(host="0.0.0.0")
    assert warnings == []


def test_default_db_creds_warn_only(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setenv("AUTH_BOOTSTRAP_PASSWORD", "un-vrai-secret-local")
    monkeypatch.setenv("NEO4J_PASSWORD", "sindia")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://sindia:sindia@127.0.0.1:5433/sindia"
    )
    warnings = check_startup_security(host="127.0.0.1")
    assert any("Postgres" in w for w in warnings)
    assert any("Neo4j" in w for w in warnings)


def test_create_app_survives_test_defaults(monkeypatch):
    """Usine app avec profil test (pas de SINDIA_HOST, auth off)."""
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.delenv("SINDIA_HOST", raising=False)
    monkeypatch.delenv("BACKEND_HOST", raising=False)
    from app.factory import create_app

    app = create_app()
    assert app.title == "SINDIA"
