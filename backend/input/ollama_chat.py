"""Appels chat LLM — Ollama natif (/api/chat) ou OpenAI-compatible distant.

``think:false`` fiable côté Ollama (contrairement à /v1).
En ``openai_compat``, POST ``{LLM_BASE_URL}/chat/completions`` + Bearer.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from input.models import get_model_name
from input.ollama_runtime import (
    ensure_mode,
    is_remote_provider,
    mode_for_role,
    ollama_root,
)


def _num_ctx() -> int:
    raw = (os.getenv("LLM_NUM_CTX") or "2048").strip()
    try:
        n = int(raw)
    except ValueError:
        n = 2048
    return max(512, min(n, 8192))


def _keep_alive() -> str | int:
    return (os.getenv("LLM_KEEP_ALIVE") or "5m").strip() or "5m"


def _ollama_native_chat(
    messages: list[dict[str, Any]],
    *,
    model_name: str,
    temperature: float,
    think: bool,
    timeout: float,
    base_url: str | None = None,
) -> str:
    url = f"{ollama_root(base_url)}/api/chat"
    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
        "think": think,
        "keep_alive": _keep_alive(),
        "options": {
            "temperature": temperature,
            "num_ctx": _num_ctx(),
        },
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()
        data = r.json()
    msg = data.get("message") or {}
    content = (msg.get("content") or "").strip()
    if content:
        return content
    thinking = (msg.get("thinking") or "").strip()
    if thinking:
        return thinking
    raise RuntimeError(f"ollama_chat: content vide ({model_name})")


def ollama_chat(
    messages: list[dict[str, Any]],
    *,
    role: str = "chitchat",
    model: str | None = None,
    temperature: float = 0.0,
    think: bool = False,
    timeout: float = 90.0,
    skip_mode_switch: bool = False,
    user_id: str | None = None,
) -> str:
    """Retourne le content assistant. Lève httpx.HTTPError / RuntimeError si échec.

    Signature stable quel que soit ``LLM_PROVIDER``.
    ``user_id`` : si le projet actif a ``sensitive_data``, force Ollama local.
    """
    if not skip_mode_switch:
        try:
            ensure_mode(mode_for_role(role))
        except Exception:
            pass
    model_name = model or get_model_name(role)

    # Contexte projet actif (session) si user_id omis
    uid = user_id
    if uid is None:
        try:
            from core.identity import DEFAULT_USER_ID

            uid = DEFAULT_USER_ID
        except Exception:
            uid = None

    if is_remote_provider(uid):
        from input.llm_provider import (
            fallback_local_enabled,
            openai_compat_chat,
        )

        try:
            return openai_compat_chat(
                messages,
                model=model_name,
                temperature=temperature,
                timeout=timeout,
            )
        except Exception:
            if not fallback_local_enabled():
                raise
            # Basculer sur Ollama local (embeddings / vision restent locaux aussi)
            local_root = os.getenv("OLLAMA_LOCAL_URL") or "http://127.0.0.1:11434"
            local_model = (
                os.getenv("LLM_FALLBACK_MODEL")
                or os.getenv("LLM_MODEL")
                or model_name
            )
            return _ollama_native_chat(
                messages,
                model_name=local_model,
                temperature=temperature,
                think=think,
                timeout=timeout,
                base_url=local_root if not local_root.endswith("/v1") else local_root,
            )

    return _ollama_native_chat(
        messages,
        model_name=model_name,
        temperature=temperature,
        think=think,
        timeout=timeout,
    )
