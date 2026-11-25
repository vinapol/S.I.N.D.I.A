"""Titre de conversation — LLM court à partir du 1er message user."""

from __future__ import annotations

import re
from concurrent.futures import Future, ThreadPoolExecutor

_MAX_LEN = 72
_SYSTEM = (
    "Tu inventes un titre court de conversation en français "
    "(3 à 7 mots), fidèle au premier message de l'utilisateur. "
    "Pas de guillemets, pas de ponctuation finale, pas de préfixe "
    "(ni « Titre : »). Réponds uniquement par le titre."
)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="conv-title")


def submit_title(message: str) -> Future[str]:
    return _POOL.submit(generate_conversation_title, message)


def fallback_title(message: str) -> str:
    line = (message or "").strip().split("\n", 1)[0].strip()
    line = re.sub(r"\s+", " ", line)
    if not line:
        return "Nouvelle conversation"
    if len(line) > _MAX_LEN:
        line = line[: _MAX_LEN - 1].rstrip() + "…"
    return line


def _clean(raw: str) -> str:
    t = (raw or "").strip().split("\n", 1)[0].strip()
    t = t.strip("«»\"'“”‘’").strip()
    t = re.sub(r"^(titre\s*[:\-–—]\s*)", "", t, flags=re.I).strip()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return ""
    if len(t) > _MAX_LEN:
        t = t[: _MAX_LEN - 1].rstrip() + "…"
    return t


def generate_conversation_title(message: str) -> str:
    """Titre IA ; repli texte si LLM indispo / vide."""
    fb = fallback_title(message)
    text = (message or "").strip()
    if not text:
        return fb
    try:
        from input.models import client_for

        client, model = client_for("chitchat")
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": text[:800]},
            ],
            max_tokens=32,
            temperature=0.4,
            timeout=12.0,
        )
        choice = (resp.choices or [None])[0]
        content = (choice.message.content if choice and choice.message else "") or ""
        cleaned = _clean(content)
        return cleaned or fb
    except Exception:
        return fb
