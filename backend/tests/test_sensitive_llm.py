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
