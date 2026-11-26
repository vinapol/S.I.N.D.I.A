"""Embeddings locaux via Ollama (/api/embeddings)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

EmbedRole = Literal["document", "query", "raw"]


def _ollama_root() -> str:
    base = (
        os.getenv("EMBEDDING_BASE_URL")
        or os.getenv("LLM_BASE_URL")
        or "http://127.0.0.1:11434/v1"
    ).rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return base or "http://127.0.0.1:11434"


EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")


def _num_ctx() -> int:
    """Plafond contexte — sans ça qwen3-embedding:0.6b monte à ~2.1 Go (ctx 2048)."""
    raw = (os.getenv("EMBEDDING_NUM_CTX") or "512").strip()
    try:
        n = int(raw)
    except ValueError:
        n = 512
    return max(128, min(n, 8192))


def _is_nomic(model: str | None = None) -> bool:
    name = (model or EMBEDDING_MODEL).casefold()
    return "nomic-embed" in name


def _with_prefix(text: str, role: EmbedRole) -> str:
    if role == "raw" or not _is_nomic():
        return text
    # nomic-embed-text v1.5 : préfixes tâche obligatoires
    if role == "query":
        if text.startswith("search_query:"):
            return text
        return f"search_query: {text}"
    if text.startswith("search_document:"):
        return text
    return f"search_document: {text}"


def embed_text(text: str, *, role: EmbedRole = "document") -> list[float]:
    """Retourne le vecteur d'embedding pour un texte."""
    text = (text or "").strip()
    if not text:
        raise ValueError("texte vide pour embedding")
    prompt = _with_prefix(text, role)

    url = f"{_ollama_root()}/api/embeddings"
    payload = {
        "model": EMBEDDING_MODEL,
        "prompt": prompt,
        "options": {"num_ctx": _num_ctx()},
        "keep_alive": os.getenv("EMBEDDING_KEEP_ALIVE", "30m"),
    }
    with httpx.Client(timeout=60.0) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()
        data = r.json()
    vec = data.get("embedding")
    if not isinstance(vec, list) or not vec:
        raise RuntimeError(f"embedding invalide: {data!r}")
    return vec


def embed_document(text: str) -> list[float]:
    return embed_text(text, role="document")


def embed_query(text: str) -> list[float]:
    return embed_text(text, role="query")


def embedding_dim() -> int:
    """Dim réelle du modèle (un appel court)."""
    return len(embed_text("dimension probe", role="raw"))
