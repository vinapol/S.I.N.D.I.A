"""Handler `POST /chat`."""
from __future__ import annotations

import asyncio

from api._deps import *  # noqa: F403
from api.handlers.chat._chat_impl import _chat_impl
from api.schemas import ChatRequest


async def chat(body: ChatRequest):
    """Chat hors event-loop (thread) pour ne pas geler health/proxy pendant le LLM."""
    try:
        return await asyncio.to_thread(_chat_impl, body)
    except Exception as exc:
        print(f"[chat] échec : {exc!r}")
        err_reply = (
            "Désolé, une erreur interne est survenue. "
            "Réessaie dans un instant — le backend reste disponible."
        )
        try:
            append_turn(
                body.session_id,
                "user",
                body.message,
                intent="ERROR",
                user_id=body.user_id,
                project_id=body.project_id,
            )
            append_turn(
                body.session_id,
                "assistant",
                err_reply,
                intent="ERROR",
                user_id=body.user_id,
                project_id=body.project_id,
            )
        except Exception:
            pass
        return {
            "ok": False,
            "intent": "ERROR",
            "session_id": body.session_id,
            "result": {"ok": False, "reply": err_reply, "error": str(exc)[:200]},
        }
