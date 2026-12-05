"""Clients Redis / Qdrant — auth optionnelle via env."""

from __future__ import annotations

from cache.redis_client import resolve_redis_url


def test_resolve_redis_url_without_password():
    assert (
        resolve_redis_url("redis://127.0.0.1:6380/0", password="")
        == "redis://127.0.0.1:6380/0"
    )


def test_resolve_redis_url_injects_password():
    url = resolve_redis_url("redis://127.0.0.1:6380/0", password="secret")
    assert url == "redis://:secret@127.0.0.1:6380/0"


def test_resolve_redis_url_keeps_existing_password():
    raw = "redis://:already@127.0.0.1:6380/0"
    assert resolve_redis_url(raw, password="other") == raw


def test_resolve_redis_url_from_env(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6380/1")
    monkeypatch.setenv("REDIS_PASSWORD", "env-pw")
    assert resolve_redis_url() == "redis://:env-pw@127.0.0.1:6380/1"


def test_qdrant_client_passes_api_key(monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:6335")
    monkeypatch.setenv("QDRANT_API_KEY", "cle-test")
    import memory.qdrant_store as qs

    qs.get_qdrant.cache_clear()
    captured: dict = {}

    class _FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(qs, "QdrantClient", _FakeClient)
    client = qs.get_qdrant()
    assert isinstance(client, _FakeClient)
    assert captured.get("api_key") == "cle-test"
    qs.get_qdrant.cache_clear()


def test_qdrant_client_without_api_key(monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:6335")
    monkeypatch.delenv("QDRANT_API_KEY", raising=False)
    import memory.qdrant_store as qs

    qs.get_qdrant.cache_clear()
    captured: dict = {}

    class _FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(qs, "QdrantClient", _FakeClient)
    qs.get_qdrant()
    assert captured.get("api_key") is None
    qs.get_qdrant.cache_clear()
