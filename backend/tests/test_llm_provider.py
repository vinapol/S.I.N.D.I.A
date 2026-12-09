"""LLM_PROVIDER=ollama | openai_compat — Scaleway / OpenAI-compatible."""

from __future__ import annotations

import logging

import httpx
import pytest

from input import llm_provider as lp
from input import ollama_chat as oc
from input import ollama_runtime as rt


@pytest.fixture(autouse=True)
def _reset_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_FALLBACK_LOCAL", "1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    # Pas de projet sensible actif qui forcerait le local pendant les tests provider
    monkeypatch.setattr(
        "session.projects.project_forces_local_llm",
        lambda _uid=None, project_id=None: False,
    )
    yield


def test_runtime_status_shows_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    st = rt.runtime_status()
    assert st["provider"] == "ollama"
    assert st["remote"] is False

    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    st2 = rt.runtime_status()
    assert st2["provider"] == "openai_compat"
    assert st2["remote"] is True


def test_ensure_mode_noop_remote(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    out = rt.ensure_mode("code")
    assert out.get("skipped") == "remote_provider"
    assert out["mode"] == "code"
    assert rt.list_loaded() == []
    assert rt.unload("x").get("skipped") == "remote_provider"


def test_openai_compat_request_format(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-secret-test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_REMOTE_RETRIES", "1")

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("Authorization", "")
        seen["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "bonjour"}}
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    class PatchedClient(real_client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)

    text = oc.ollama_chat(
        [{"role": "user", "content": "salut"}],
        role="chitchat",
        model="mistral-small-test",
        skip_mode_switch=True,
        user_id="moise",
    )
    assert text == "bonjour"
    assert seen["url"].endswith("/v1/chat/completions")
    assert seen["auth"] == "Bearer scw-secret-test-key"
    assert b"mistral-small-test" in seen["body"]


def test_api_key_never_in_logs(monkeypatch, caplog):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-NEVER-LOG-THIS")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_REMOTE_RETRIES", "2")
    monkeypatch.setenv("LLM_FALLBACK_LOCAL", "0")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "busy"})

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)
    monkeypatch.setattr(lp.time, "sleep", lambda _s: None)

    with caplog.at_level(logging.WARNING, logger="sindia.llm"):
        with pytest.raises(httpx.HTTPStatusError):
            lp.openai_compat_chat(
                [{"role": "user", "content": "x"}],
                model="m",
                timeout=5.0,
            )
    blob = "\n".join(r.message for r in caplog.records)
    assert "scw-NEVER-LOG-THIS" not in blob
    assert "Authorization: Bearer scw" not in blob
    assert "***" in blob or "503" in blob


def test_fallback_on_503(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "scw-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.scaleway.ai/v1")
    monkeypatch.setenv("LLM_FALLBACK_LOCAL", "1")
    monkeypatch.setenv("LLM_REMOTE_RETRIES", "1")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "qwen2.5:3b")

    def handler(request: httpx.Request) -> httpx.Response:
        if "chat/completions" in str(request.url):
            return httpx.Response(503, text="unavailable")
        # Ollama native fallback
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "local-ok"}},
        )

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)
    monkeypatch.setattr(lp.time, "sleep", lambda _s: None)

    text = oc.ollama_chat(
        [{"role": "user", "content": "hi"}],
        model="remote-model",
        skip_mode_switch=True,
        user_id="moise",
    )
    assert text == "local-ok"


def test_ollama_mode_unchanged(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "/api/chat" in str(request.url)
        assert "Authorization" not in request.headers
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": "ollama-ok"}},
        )

    transport = httpx.MockTransport(handler)

    class PatchedClient(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = transport
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "Client", PatchedClient)

    text = oc.ollama_chat(
        [{"role": "user", "content": "hi"}],
        model="qwen2.5:3b",
        skip_mode_switch=True,
    )
    assert text == "ollama-ok"
