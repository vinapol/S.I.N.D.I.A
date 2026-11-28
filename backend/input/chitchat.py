"""Réponse conversationnelle (CHITCHAT) avec personnalité + historique + faits mémoire."""

from __future__ import annotations

import os
import re
from typing import Any

from input.ollama_chat import ollama_chat
from input.persona import CHITCHAT_PROMPT
from core.identity import DEFAULT_USER_ID

# Fenêtre courte dans le prompt — l'historique UI/SQL n'est pas tronqué ici.
_PROMPT_WINDOW = int(os.getenv("CHAT_PROMPT_WINDOW", "8"))

# Small talk → ne pas forcer briefing / pivot pro.
_SOCIAL_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:salut|hey|coucou|bonjour|bonsoir|hello)\b|"
    r"ça\s*va|comment\s*(?:ça\s*)?va|comment\s*vas[- ]tu|"
    r"\b(?:soirée|café|papoter|discuter)\b|"
    r"rien\s+de\s+(?:précis|sérieux)|juste\s+(?:discut|parler|papoter)|"
    r"comme\s+si\s+on\s+(?:prenait|était)|"
    r"t['’]?as\s+passé|journée\s+chargée|"
    r"truc\s+léger|raconte[- ]moi|pas\s+de\s+projets|"
    r"comment\s+tu\s+te\s+sens"
    r")"
)


def _is_social(message: str) -> bool:
    return bool(_SOCIAL_RE.search(message or ""))


def _build_messages(
    message: str,
    user_id: str,
    history: list[dict[str, Any]] | None,
    memory_facts: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    social = _is_social(message)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": CHITCHAT_PROMPT},
        {
            "role": "system",
            "content": f"Interlocuteur: user_id={user_id}",
        },
    ]

    if memory_facts and not social:
        lines = []
        for f in memory_facts[:8]:
            content = (f.get("content") or "").strip()
            if content:
                score = f.get("score")
                extra = f" (score {score:.2f})" if isinstance(score, (int, float)) else ""
                lines.append(f"- {content}{extra}")
        if lines:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "Faits en mémoire (optionnel — cite seulement si ça "
                        "colle vraiment à ce qu'il dit ; ne détourne pas le fil) :\n"
                        + "\n".join(lines)
                    ),
                }
            )

    # Briefing proactif : pas pendant un papotage (on le garde pour plus tard).
    if not social:
        try:
            from world.briefing import consume_pending_for_chat

            briefing = consume_pending_for_chat(user_id)
            if briefing:
                messages.append(
                    {
                        "role": "system",
                        "content": (
                            "Briefing système à mentionner naturellement en 1–2 phrases "
                            "(ne pas inventer d'autres actions) :\n"
                            + briefing
                        ),
                    }
                )
        except Exception:
            pass

    recent = [
        t
        for t in (history or [])
        if t.get("role") in {"user", "assistant"} and (t.get("content") or "").strip()
    ][-max(2, _PROMPT_WINDOW) :]
    for turn in recent:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    if (
        not messages
        or messages[-1].get("role") != "user"
        or messages[-1].get("content") != message
    ):
        messages.append({"role": "user", "content": message})

    return messages


def chitchat(
    message: str,
    user_id: str = DEFAULT_USER_ID,
    history: list[dict[str, Any]] | None = None,
    memory_facts: list[dict[str, Any]] | None = None,
) -> dict:
    try:
        reply = ollama_chat(
            _build_messages(message, user_id, history, memory_facts),
            role="chitchat",
            temperature=0.7,
            think=False,
            timeout=90.0,
        ).strip()
        return {"ok": True, "reply": reply}
    except Exception as e:
        return {"ok": False, "reply": f"Chitchat échoué : {e}"}
