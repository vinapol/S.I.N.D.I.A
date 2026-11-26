"""
Catalogue des modèles LLM / vision.

Un seul `.env` peut pointer plusieurs modèles Ollama (ou APIs).
Le déterminisme ne choisit pas le modèle : le *tool* ou la couche Input oui.
"""

from __future__ import annotations

import os
from functools import lru_cache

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


@lru_cache(maxsize=4)
def get_llm_client(base_url: str | None = None, api_key: str | None = None) -> OpenAI:
    return OpenAI(
        base_url=base_url or os.getenv("LLM_BASE_URL"),
        api_key=api_key or os.getenv("LLM_API_KEY", "ollama"),
    )


def client_for(role: str) -> tuple[OpenAI, str]:
    """Retourne (client, model_name) pour un rôle.

    Bascule Ollama (instruct XOR coder) avant l'appel si possible.
    """
    try:
        from input.ollama_runtime import ensure_mode, mode_for_role

        ensure_mode(mode_for_role(role))
    except Exception:
        pass
    return get_llm_client(), get_model_name(role)
