"""
Catalogue des modèles LLM / vision.

Un seul `.env` peut pointer plusieurs modèles Ollama (ou APIs).
Le déterminisme ne choisit pas le modèle : le *tool* ou la couche Input oui.

Tout client OpenAI pointant vers une base **payante** (Scaleway) passe par un
wrapper qui enregistre ``usage`` à chaque ``chat.completions`` / ``embeddings``.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from openai import OpenAI

# Rôles → variable d'env (fallback LLM_MODEL)
MODEL_ENV: dict[str, str] = {
    "parse": "LLM_MODEL_PARSE",
    "chitchat": "LLM_MODEL_CHITCHAT",
    "code": "LLM_MODEL_CODE",
    "math": "LLM_MODEL_MATH",
    "vision": "LLM_MODEL_VISION",
}


def get_model_name(role: str) -> str:
    env_key = MODEL_ENV.get(role, "LLM_MODEL")
    return os.getenv(env_key) or os.getenv("LLM_MODEL", "qwen2.5:3b")


def _base_is_billable(base_url: str | None) -> bool:
    raw = (base_url or os.getenv("LLM_BASE_URL") or "").strip().casefold()
    if not raw:
        return False
    if "127.0.0.1" in raw or "localhost" in raw:
        return False
    try:
        from input.llm_provider import llm_provider

        return llm_provider() == "openai_compat"
    except Exception:
        return "scaleway" in raw or "openai.com" in raw


def _peek_uid() -> str | None:
    try:
        from auth.bind_user import peek_bound_user

        return peek_bound_user()
    except Exception:
        return None


def _record_resp(model: str | None, resp: Any) -> None:
    try:
        from input.llm_usage import record_openai_response

        record_openai_response(
            user_id=_peek_uid(),
            model=model,
            provider="openai_compat",
            response=resp,
        )
    except Exception:
        pass


class _RecordingCompletions:
    def __init__(self, inner: Any):
        self._inner = inner

    def create(self, *args: Any, **kwargs: Any) -> Any:
        resp = self._inner.create(*args, **kwargs)
        _record_resp(kwargs.get("model"), resp)
        return resp

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _RecordingEmbeddings:
    def __init__(self, inner: Any):
        self._inner = inner

    def create(self, *args: Any, **kwargs: Any) -> Any:
        resp = self._inner.create(*args, **kwargs)
        _record_resp(kwargs.get("model"), resp)
        return resp

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class UsageRecordingOpenAI:
    """Proxy OpenAI : compte les tokens sur endpoints payants."""

    def __init__(self, client: OpenAI):
        self._client = client
        self.chat = type("ChatProxy", (), {})()
        self.chat.completions = _RecordingCompletions(client.chat.completions)
        if hasattr(client, "embeddings"):
            self.embeddings = _RecordingEmbeddings(client.embeddings)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def _wrap_if_billable(client: OpenAI, base_url: str | None) -> OpenAI:
    if not _base_is_billable(base_url):
        return client
    return UsageRecordingOpenAI(client)  # type: ignore[return-value]


@lru_cache(maxsize=8)
def get_llm_client(base_url: str | None = None, api_key: str | None = None) -> OpenAI:
    resolved_base = base_url if base_url is not None else os.getenv("LLM_BASE_URL")
    raw = OpenAI(
        base_url=resolved_base,
        api_key=api_key or os.getenv("LLM_API_KEY", "ollama"),
    )
    return _wrap_if_billable(raw, resolved_base)


def client_for(
    role: str,
    *,
    user_id: str | None = None,
    project_id: str | None = None,
) -> tuple[OpenAI, str]:
    """Retourne (client, model_name) pour un rôle.

    Bascule Ollama (instruct XOR coder) avant l'appel si possible.
    Projet ``sensitive_data`` → client local même si LLM_PROVIDER distant.
    """
    try:
        from input.ollama_runtime import ensure_mode, mode_for_role

        ensure_mode(mode_for_role(role))
    except Exception:
        pass

    force_local = False
    try:
        from input.llm_provider import is_remote_provider, llm_provider, local_ollama_base_url

        if llm_provider() == "openai_compat" and not is_remote_provider(
            user_id, project_id=project_id
        ):
            force_local = True
            local_base = local_ollama_base_url()
        else:
            local_base = ""
    except Exception:
        from input.llm_provider import llm_provider, local_ollama_base_url

        force_local = llm_provider() == "openai_compat"
        local_base = local_ollama_base_url() if force_local else ""

    if force_local:
        local_model = (
            os.getenv("LLM_FALLBACK_MODEL")
            or os.getenv("OLLAMA_MODEL")
            or "qwen2.5:3b"
        ).strip()
        return (
            get_llm_client(base_url=local_base, api_key="ollama"),
            local_model,
        )
    return get_llm_client(), get_model_name(role)
