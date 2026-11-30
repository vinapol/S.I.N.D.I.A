"""Tickets Texer assignés — rappel chat déterministe via MCP list_tasks."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from core.identity import DEFAULT_USER_ID

TEXER_SERVER = (os.getenv("TEXER_MCP_SERVER") or "texer").strip()
TEXER_USER_ID = (os.getenv("TEXER_USER_ID") or "").strip()
_DEFAULT_STATUSES = "TODO,IN_PROGRESS,REVIEW"


def _parse_tasks_payload(text: str) -> list[dict[str, Any]]:
    """Extrait le tableau JSON du texte renvoyé par list_tasks."""
    raw = (text or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for key in ("data", "tasks", "items"):
                items = data.get(key)
                if isinstance(items, list):
                    return [x for x in items if isinstance(x, dict)]
    except json.JSONDecodeError:
        pass
    m = re.search(r"\[[\s\S]*\]", raw)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def _line(task: dict[str, Any]) -> str:
    title = str(task.get("title") or "sans titre").strip()
    status = str(task.get("status") or "?").strip()
    prio = str(task.get("priority") or "").strip()
    due = task.get("dueDate")
    due_s = ""
    if isinstance(due, str) and due[:10]:
        due_s = f" · échéance {due[:10]}"
    prio_s = f" · {prio}" if prio else ""
    return f"— [{status}]{prio_s} {title}{due_s}"


def fetch_my_tasks(
    *,
    assigned_user_id: str | None = None,
    status_in: str = _DEFAULT_STATUSES,
    limit: int = 20,
) -> dict[str, Any]:
    """Appelle Texer MCP list_tasks pour l'utilisateur configuré."""
    aid = (assigned_user_id or TEXER_USER_ID).strip()
    if not aid:
        return {
            "ok": False,
            "error": "TEXER_USER_ID manquant dans backend/.env",
            "tasks": [],
        }
    from tools.mcp_client import mcp_call

    out = mcp_call(
        DEFAULT_USER_ID,
        TEXER_SERVER,
        "list_tasks",
        {
            "assignedUserId": aid,
            "statusIn": status_in,
            "fields": "summary",
            "limit": int(limit),
        },
    )
    if not out.get("ok"):
        return {
            "ok": False,
            "error": out.get("error") or "échec MCP list_tasks",
            "tasks": [],
            "mcp": out,
        }
    tasks = _parse_tasks_payload(str(out.get("result") or ""))
    return {
        "ok": True,
        "assigned_user_id": aid,
        "tasks": tasks,
        "count": len(tasks),
        "mcp": out,
    }


def format_my_texer_tasks(user_id: str = DEFAULT_USER_ID) -> str:
    """Narration courte des tickets ouverts assignés (sans LLM)."""
    del user_id  # mapping via TEXER_USER_ID (1 poste local)
    data = fetch_my_tasks()
    if not data.get("ok"):
        err = data.get("error") or "inconnu"
        if "TEXER_USER_ID" in str(err):
            return (
                "Tickets Texer : configure `TEXER_USER_ID` dans backend/.env "
                "(CUID de ton compte Texer), puis redémarre l’API."
            )
        return f"Tickets Texer indisponibles : {err}"

    tasks = data.get("tasks") or []
    if not tasks:
        return "Aucun ticket ouvert ne t’est attribué sur Texer (TODO / IN_PROGRESS / REVIEW)."

    lines = [f"Tes tickets Texer ouverts ({len(tasks)}) :"]
    for t in tasks[:20]:
        lines.append(_line(t))
    if len(tasks) > 20:
        lines.append(f"… +{len(tasks) - 20} autres")
    return "\n".join(lines)
