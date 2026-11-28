"""Reformulation LLM d'une query web (phrase naturelle → mots-clés moteur)."""

from __future__ import annotations

import os
import re

_REWRITE_TIMEOUT = float(os.getenv("WEB_SEARCH_REWRITE_TIMEOUT", "12") or "12")
_REWRITE_ENABLED = (os.getenv("WEB_SEARCH_REWRITE", "1") or "1").strip() not in {
    "0",
    "false",
    "no",
    "off",
}

_REWRITE_SYSTEM = """Tu reformules une demande utilisateur en UNE query de moteur de recherche.
Réponds UNIQUEMENT avec la query (mots-clés), sans guillemets, sans phrase, sans markdown.
Garde la langue du sujet (FR ou EN). 3 à 12 mots utiles. Pas de politesse."""


def deterministic_search_query(message: str | None, query: str | None = None) -> str:
    """Filet sans LLM : query parse ou message nettoyé."""
    q = (query or "").strip()
    if q and len(q.split()) <= 14 and not re.search(
        r"(?i)^\s*(?:tu\s+)?(?:peux|pourrais)", q
    ):
        return q[:300]
    text = (message or query or "").strip()
    if not text:
        return ""
    try:
        from input.parse_guard import _extract_search_query

        return _extract_search_query(text)[:300]
    except Exception:
        return text[:300]


def _needs_llm_rewrite(fallback: str, message: str | None = None) -> bool:
    """Évite un appel Ollama si la query déterministe est déjà exploitable."""
    fb = (fallback or "").strip()
    if not fb:
        return bool((message or "").strip())
    # Mots-clés déjà propres (fast_path / extract) → pas de 2e LLM
    if len(fb.split()) <= 12 and not re.search(
        r"(?i)(?:tu\s+)?(?:peux|pourrais)|[?？]", fb
    ):
        return False
    return True


def rewrite_search_query(message: str | None, query: str | None = None) -> str:
    """Query courte pour Brave/DDG. LLM seulement si le filet n'est pas assez propre."""
    fallback = deterministic_search_query(message, query)
    if not _REWRITE_ENABLED:
        return fallback
    if not _needs_llm_rewrite(fallback, message):
        return fallback
    user_bits = []
    if message and message.strip():
        user_bits.append(f"Message: {message.strip()[:500]}")
    if query and query.strip() and query.strip() != (message or "").strip():
        user_bits.append(f"Query parse: {query.strip()[:300]}")
    if not user_bits:
        return fallback
    try:
        from input.ollama_chat import ollama_chat

        raw = ollama_chat(
            [
                {"role": "system", "content": _REWRITE_SYSTEM},
                {"role": "user", "content": "\n".join(user_bits)},
            ],
            role="parse",
            temperature=0.0,
            think=False,
            timeout=max(3.0, min(_REWRITE_TIMEOUT, 8.0)),
            skip_mode_switch=True,
        )
        line = (raw or "").strip().splitlines()[0].strip().strip("\"'`")
        # Refuse dump JSON / phrases trop longues
        if not line or line.startswith("{") or len(line) > 200:
            return fallback
        if len(line.split()) > 18:
            return fallback
        return line[:300]
    except Exception:
        return fallback
