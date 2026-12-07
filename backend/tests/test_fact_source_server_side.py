"""#45 H3 — source des faits fixée côté serveur, claims client/LLM ignorés."""

from __future__ import annotations

from memory.trust import is_external_source, resolve_fact_source


def test_resolve_user_api_ignores_elevated_claim():
    assert resolve_fact_source(channel="user_api", claimed="graphe") == "user"
    assert resolve_fact_source(channel="http", claimed="graph") == "user"
    assert resolve_fact_source(channel="chat", claimed="system") == "user"


def test_resolve_llm_channel_always_llm():
    assert resolve_fact_source(channel="llm", claimed="graphe") == "llm"
    assert resolve_fact_source(channel="tool", claimed="user") == "llm"
    assert is_external_source("llm") is True


def test_resolve_server_keeps_trusted_claimed():
    assert resolve_fact_source(channel="server", claimed="web:https://ex.test/a") == (
        "web:https://ex.test/a"
    )
    assert resolve_fact_source(channel="server", claimed="graphe") == "graphe"
    assert resolve_fact_source(channel="server", claimed="") == "system"


def test_resolve_channel_required():
    import pytest

    with pytest.raises(ValueError, match="channel_required"):
        resolve_fact_source(channel="", claimed="graphe")
    with pytest.raises(ValueError, match="channel_required"):
        resolve_fact_source(channel="   ", claimed="system")


def test_create_memory_api_channel_ignores_client_source(monkeypatch):
    captured: dict = {}

    def fake_conn():
        class C:
            def execute(self, *a, **k):
                class R:
                    def fetchone(self_inner):
                        return {
                            "id": "f1",
                            "content": captured.get("content"),
                            "tags": captured.get("tags") or [],
                            "created_at": None,
                            "user_id": "u",
                            "valid_from": None,
                            "valid_until": None,
                            "source": captured.get("source"),
                            "confiance": 1.0,
                        }

                # capture INSERT args
                if a and "INSERT INTO facts" in str(a[0]):
                    params = a[1]
                    captured["content"] = params[0]
                    captured["tags"] = params[1]
                    captured["source"] = params[3]
                return R()

            def commit(self):
                return None

            def rollback(self):
                return None

            def close(self):
                return None

        return C()

    monkeypatch.setattr("memory.create_memory.get_connection", fake_conn)
    monkeypatch.setattr(
        "memory.create_memory.ensure_table", lambda conn: None
    )
    monkeypatch.setattr(
        "memory.create_memory.ensure_source", lambda conn, source: None
    )
    monkeypatch.setattr(
        "memory.create_memory.detect_and_mark",
        lambda *a, **k: [],
    )
    monkeypatch.setattr(
        "memory.create_memory.commit_graph_for_fact",
        lambda *a, **k: {"ok": True, "links": [], "written": True},
    )
    monkeypatch.setattr(
        "memory.create_memory.propose_candidates",
        lambda *a, **k: [],
    )
    monkeypatch.setattr(
        "memory.create_memory.upsert_fact",
        lambda **k: None,
    )

    from memory.create_memory import create_memory

    out = create_memory(
        content="fait client",
        tags=[],
        user_id="u",
        source="graphe",
        channel="user_api",
    )
    assert out["ok"] is True
    assert captured["source"] == "user"

    out2 = create_memory(
        content="fait llm",
        tags=[],
        user_id="u",
        source="graphe",
        channel="llm",
    )
    assert out2["ok"] is True
    assert captured["source"] == "llm"
    assert "external" in (captured.get("tags") or [])


def test_memory_facts_create_handler_forces_user(monkeypatch):
    import importlib

    mod = importlib.import_module("api.handlers.memory.memory_facts_create")
    from api.schemas import FactCreate

    seen = {}

    def fake_create_memory(**kwargs):
        seen.update(kwargs)
        return {"ok": True, "data": {"source": kwargs.get("channel")}}

    monkeypatch.setattr(mod, "create_memory", fake_create_memory)
    body = FactCreate(
        user_id="u",
        content="x",
        tags=[],
        source="graphe",
        confiance=1.0,
    )
    mod.memory_facts_create(body)
    assert seen.get("channel") == "user_api"
    assert seen.get("source") == "graphe"  # claim transmis mais ignoré via channel
