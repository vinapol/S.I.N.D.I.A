"""API historique de chat (append / get / clear / list)."""

from __future__ import annotations

import os
from typing import Any, Literal

from session import store
from core.identity import DEFAULT_USER_ID

Role = Literal["user", "assistant"]

# Nombre max de tours gardés (user+assistant comptent chacun 1)
MAX_TURNS = int(os.getenv("CHAT_HISTORY_MAX_TURNS", "40"))


def get_history(session_id: str) -> list[dict[str, Any]]:
    return store.load(session_id)


def append_turn(
    session_id: str,
    role: Role,
    content: str,
    *,
    intent: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    title: str | None = None,
    project_id: str | None = None,
) -> list[dict[str, Any]]:
    store.ensure(session_id, user_id=user_id, project_id=project_id)
    turns = store.load(session_id)
    turn: dict[str, Any] = {"role": role, "content": content}
    if intent:
        turn["intent"] = intent
    turns.append(turn)
    if len(turns) > MAX_TURNS:
        turns = turns[-MAX_TURNS:]

    # Titre IA (ou fourni) une seule fois, au 1er message user
    save_title = None
    if role == "user":
        existing = store.get(session_id)
        if existing and existing.get("title") in (None, "", "Nouvelle conversation"):
            if title and title.strip():
                save_title = title.strip()
            else:
                from session.title_gen import generate_conversation_title

                save_title = generate_conversation_title(content)

    store.save(
        session_id,
        turns,
        user_id=user_id,
        title=save_title,
        project_id=project_id,
    )
    return turns


def update_conversation(
    session_id: str,
    *,
    title: str | None = None,
    project_id: str | None = None,
    clear_project: bool = False,
) -> dict[str, Any]:
    try:
        row = store.update_meta(
            session_id,
            title=title,
            project_id=project_id,
            clear_project=clear_project,
        )
        if not row:
            return {"ok": False, "error": "conversation introuvable"}
        return {"ok": True, "data": row}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def clear_history(session_id: str) -> None:
    store.delete(session_id)


def delete_conversation(session_id: str) -> dict[str, Any]:
    try:
        if not store.get(session_id):
            return {"ok": False, "error": "conversation introuvable"}
        store.delete(session_id)
        return {"ok": True, "id": session_id}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def list_conversations(
    user_id: str,
    *,
    project_id: str | None = None,
    scope: str = "base",
) -> dict[str, Any]:
    try:
        return {
            "ok": True,
            "data": store.list_for_user(
                user_id, project_id=project_id, scope=scope
            ),
            "scope": scope,
            "project_id": project_id if scope == "project" else None,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def get_conversation(session_id: str) -> dict[str, Any]:
    try:
        row = store.get(session_id)
        if not row:
            return {"ok": False, "error": "conversation introuvable"}
        return {"ok": True, "data": row}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def create_conversation(
    user_id: str,
    title: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    try:
        return {
            "ok": True,
            "data": store.create(
                user_id=user_id, title=title, project_id=project_id
            ),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
