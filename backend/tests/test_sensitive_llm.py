"""Projet données sensibles → jamais d'appel LLM distant (fail-closed DB)."""

from __future__ import annotations

import logging

import httpx
import pytest

from input import llm_provider as lp
from input import ollama_chat as oc
from session import projects as proj


def test_list_projects_failure_forces_local(monkeypatch, caplog):
    """Panne DB : list_projects ok=False → local, aucun appel Scaleway."""
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-should-not-be-used")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_FALLBACK_LOCAL", "0")

    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": False,
            "projects": [],
            "error": "connection refused",
        },
    )

    with caplog.at_level(logging.WARNING, logger="sindia.session.projects"):
        assert proj.project_forces_local_llm("moise") is True
    assert any("fail-closed" in r.message for r in caplog.records)
    assert lp.is_remote_provider("moise") is False

    remote_hits = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "chat/completions" in str(request.url):
            remote_hits["n"] += 1
            return httpx.Response(500, text="should not happen")
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "local-only"}},
        )

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)

    text = oc.ollama_chat(
        [{"role": "user", "content": "contacts prospects"}],
        model="mistral-remote",
        user_id="moise",
        skip_mode_switch=True,
    )
    assert text == "local-only"
    assert remote_hits["n"] == 0


def test_missing_user_id_fail_closed(monkeypatch, caplog):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    with caplog.at_level(logging.WARNING, logger="sindia.llm"):
        assert lp.is_remote_provider(None) is False
    assert any("user_id manquant" in r.message for r in caplog.records)


def test_sensitive_project_never_calls_remote(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-should-not-be-used")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_FALLBACK_LOCAL", "0")

    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p1",
                    "name": "Prospects",
                    "kind": "pro",
                    "sensitive_data": True,
                    "active": True,
                }
            ],
        },
    )

    assert proj.project_forces_local_llm("moise") is True
    assert lp.is_remote_provider("moise") is False

    remote_hits = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "chat/completions" in str(request.url):
            remote_hits["n"] += 1
            return httpx.Response(500, text="should not happen")
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "local-only"}},
        )

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)

    text = oc.ollama_chat(
        [{"role": "user", "content": "contacts prospects"}],
        model="mistral-remote",
        user_id="moise",
        skip_mode_switch=True,
    )
    assert text == "local-only"
    assert remote_hits["n"] == 0


def test_conversation_project_id_beats_global_active(monkeypatch):
    """Le projet de la conversation prime sur le flag active global."""
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p-global",
                    "name": "Sandbox",
                    "kind": "code",
                    "sensitive_data": False,
                    "active": True,
                },
                {
                    "id": "p-conv",
                    "name": "Prospects",
                    "kind": "pro",
                    "sensitive_data": True,
                    "active": False,
                },
            ],
        },
    )
    assert proj.project_forces_local_llm("moise") is False
    assert proj.project_forces_local_llm("moise", project_id="p-conv") is True
    assert lp.is_remote_provider("moise", project_id="p-conv") is False
    assert lp.is_remote_provider("moise", project_id="p-global") is True


def test_llm_scope_ignores_client_spoof(monkeypatch):
    """Portée dispatch : claim client non-sensible ignoré si conv sensible."""
    from session.llm_scope import conversation_llm_scope

    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p-safe",
                    "name": "Sandbox",
                    "sensitive_data": False,
                    "active": True,
                },
                {
                    "id": "p-secret",
                    "name": "Prospects",
                    "sensitive_data": True,
                    "active": False,
                },
            ],
        },
    )
    monkeypatch.setattr(
        "session.llm_scope.project_id_from_session",
        lambda _uid, _sid: "p-secret",
    )
    with conversation_llm_scope("moise", "sess-1"):
        # Spoof client : projet non sensible ou absent
        assert lp.is_remote_provider("moise", project_id="p-safe") is False
        assert lp.is_remote_provider("moise", project_id=None) is False
        # client_for / ollama sans project_id explicite → ContextVar
        assert lp.is_remote_provider("moise") is False

    # Hors portée : le claim explicite reprend la main
    assert lp.is_remote_provider("moise", project_id="p-safe") is True


def test_llm_scope_covers_client_for_without_project_id(monkeypatch):
    """Hors chitchat : client_for lit la ContextVar (pas le projet active global)."""
    from input.models import client_for
    from session.llm_scope import set_conversation_project, reset_conversation_project

    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p-safe",
                    "name": "Sandbox",
                    "sensitive_data": False,
                    "active": True,
                },
                {
                    "id": "p-secret",
                    "name": "Prospects",
                    "sensitive_data": True,
                    "active": False,
                },
            ],
        },
    )
    token = set_conversation_project("p-secret")
    try:
        # Sans project_id : avant → global non sensible (remote) ; avec scope → local
        assert lp.is_remote_provider("moise") is False
        client, _model = client_for("parse", user_id="moise")
        # client local = base Ollama (api_key ollama) plutôt que Scaleway
        base = str(getattr(client, "base_url", "") or "")
        assert "scaleway" not in base.casefold()
    finally:
        reset_conversation_project(token)


def test_local_ollama_base_ignores_embedding_url(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://evil.example/v1")
    monkeypatch.delenv("OLLAMA_LOCAL_URL", raising=False)
    base = lp.local_ollama_base_url()
    assert "evil.example" not in base
    assert "127.0.0.1" in base or "localhost" in base


def test_list_projects_get_connection_inside_try(monkeypatch):
    """get_connection hors try → 500 ; doit renvoyer ok=False."""

    def boom():
        raise RuntimeError("could not connect to server")

    monkeypatch.setattr("db.get_connection", boom)
    out = proj.list_projects("moise")
    assert out.get("ok") is False
    assert out.get("projects") == []


def test_recherche_contrat_can_use_remote_when_flag_off(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-ok")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")

    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p-rc",
                    "name": "Recherche contrat",
                    "kind": "pro",
                    "sensitive_data": False,
                    "active": True,
                }
            ],
        },
    )
    assert proj.project_forces_local_llm("moise") is False
    assert lp.is_remote_provider("moise") is True


def test_non_sensitive_can_use_remote(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-ok")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_REMOTE_RETRIES", "1")

    monkeypatch.setattr(
        proj,
        "list_projects",
        lambda _uid=None: {
            "ok": True,
            "projects": [
                {
                    "id": "p2",
                    "name": "Sandbox",
                    "kind": "code",
                    "sensitive_data": False,
                    "active": True,
                }
            ],
        },
    )
    assert lp.is_remote_provider("moise") is True

    def handler(request: httpx.Request) -> httpx.Response:
        assert "chat/completions" in str(request.url)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "remote-ok"}}]},
        )

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)

    text = oc.ollama_chat(
        [{"role": "user", "content": "hi"}],
        model="mistral-remote",
        user_id="moise",
        skip_mode_switch=True,
    )
    assert text == "remote-ok"
