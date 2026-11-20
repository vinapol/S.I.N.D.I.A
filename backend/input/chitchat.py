"""Réponse conversationnelle (CHITCHAT) avec personnalité + historique + faits mémoire."""

from __future__ import annotations

from typing import Any

from input.models import client_for
from input.persona import PERSONA_PROMPT


def _build_messages(
    message: str,
    user_id: str,
    history: list[dict[str, Any]] | None,
    memory_facts: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": PERSONA_PROMPT},
        {
            "role": "system",
            "content": f"Interlocuteur: user_id={user_id}",
        },
    ]

    if memory_facts:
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
                    "content": "Faits en mémoire (utilise-les si pertinents) :\n"
                    + "\n".join(lines),
                }
            )

    for turn in history or []:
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
    user_id: str = "moise",
    history: list[dict[str, Any]] | None = None,
    memory_facts: list[dict[str, Any]] | None = None,
) -> dict:
    client, model = client_for("chitchat")
    try:
        r = client.chat.completions.create(
            model=model,
            temperature=0.6,
            messages=_build_messages(message, user_id, history, memory_facts),
        )
        reply = (r.choices[0].message.content or "").strip()
        return {"ok": True, "reply": reply}
    except Exception as e:
        return {"ok": False, "reply": f"Chitchat échoué : {e}"}
