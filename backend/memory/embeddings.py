"""Embeddings locaux via Ollama (/api/embeddings)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

# base type http://127.0.0.1:11434/v1 → racine Ollama sans /v1
def _ollama_root() -> str:
    base = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return base or "http://127.0.0.1:11434"


EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "qwen3-embedding:0.6b")


def embed_text(text: str) -> list[float]:
    """Retourne le vecteur d'embedding pour un texte."""
    text = (text or "").strip()
    if not text:
        raise ValueError("texte vide pour embedding")

    url = f"{_ollama_root()}/api/embeddings"
    with httpx.Client(timeout=60.0) as client:
        r = client.post(url, json={"model": EMBEDDING_MODEL, "prompt": text})
        r.raise_for_status()
        data = r.json()
    vec = data.get("embedding")
    if not isinstance(vec, list) or not vec:
        raise RuntimeError(f"embedding invalide: {data!r}")
    return vec


def embedding_dim() -> int:
    """Dim réelle du modèle (un appel court)."""
    return len(embed_text("dimension probe"))
