"""Appels Ollama natifs (/api/chat) — think:false fiable (contrairement à /v1)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from input.models import get_model_name
from input.ollama_runtime import ensure_mode, mode_for_role, ollama_root


def _num_ctx() -> int:
    raw = (os.getenv("LLM_NUM_CTX") or "2048").strip()
    try:
        n = int(raw)
    except ValueError:
        n = 2048
    return max(512, min(n, 8192))


def _keep_alive() -> str | int:
    return (os.getenv("LLM_KEEP_ALIVE") or "5m").strip() or "5m"


def ollama_chat(
    messages: list[dict[str, Any]],
    *,
    role: str = "chitchat",
    model: str | None = None,
    temperature: float = 0.0,
    think: bool = False,
    timeout: float = 90.0,
    skip_mode_switch: bool = False,
) -> str:
    """Retourne le content assistant. Lève httpx.HTTPError / RuntimeError si échec."""
    if not skip_mode_switch:
        try:
            ensure_mode(mode_for_role(role))
        except Exception:
            pass
    model_name = model or get_model_name(role)
    url = f"{ollama_root()}/api/chat"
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
    # filet qwen3
    thinking = (msg.get("thinking") or "").strip()
    if thinking:
        return thinking
    raise RuntimeError(f"ollama_chat: content vide ({model_name})")
