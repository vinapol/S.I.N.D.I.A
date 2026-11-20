"""Dispatch : route_task → tool → narration naturelle (ou chitchat)."""

from __future__ import annotations

import re
from typing import Any

from core.replies import prepare_args
from core.route_task import route_task
from input.chitchat import chitchat
from input.narrate import narrate
from memory.recall_memory import recall_memory
from tools.registry import get_tool

_PERSONAL_RECALL = re.compile(
    r"(?i)\b("
    r"mon\s+nom|ma\s+nom|m['’]appelle|"
    r"quel(?:le)?\s+(?:est\s+)?mon\b|"
    r"qu['’]est[- ]ce que je\b|"
    r"quel(?:le)?\s+sport\b|"
    r"tu te souviens\b|"
    r"rappelle[- ]moi\b"
    r")"
)


def _run_tool(task: str, args: dict, user_message: str) -> dict:
    fn = get_tool(task)
    if fn is None:
        return {
            "ok": False,
            "reply": narrate(
                user_message,
                task=task,
                result={"ok": False, "error": f"outil inconnu: {task}"},
            ),
        }

    call_args = prepare_args(task, args)
    result = fn(**call_args)

    if (
        task == "recall_memory"
        and result.get("ok")
        and not (result.get("data") or [])
        and call_args.get("query")
    ):
        wider = dict(call_args)
        wider["query"] = None
        result = fn(**wider)

    # Données brutes + voix naturelle
    spoken = narrate(user_message, task=task, result=result)
    out = dict(result)
    out["reply"] = spoken
    return out


def dispatch(
    intent: str,
    payload: dict,
    message: str,
    history: list[dict[str, Any]] | None = None,
) -> dict:
    user_id = payload.get("user_id", "moise")

    if intent == "CHITCHAT" and _PERSONAL_RECALL.search(message or ""):
        intent = "RECALL"
        payload = {**payload, "query": payload.get("query") or message}

    decision = route_task(intent, payload)
    if not decision["ok"]:
        err = decision.get("message") or decision.get("error") or "routage refusé"
        return {
            **decision,
            "reply": narrate(
                message,
                task=None,
                result={"ok": False, "error": err},
            ),
        }

    task = decision["task"]
    args = decision["args"] or {}

    if task is None:
        memory_facts: list[dict] = []
        try:
            hit = recall_memory(user_id=user_id, query=message)
            if hit.get("ok"):
                memory_facts = list(hit.get("data") or [])[:5]
        except Exception:
            memory_facts = []

        return chitchat(
            message,
            user_id=user_id,
            history=history,
            memory_facts=memory_facts,
        )

    return _run_tool(task, args, message)
