"""API historique de chat (append / get / clear / list)."""

from __future__ import annotations

import os
from typing import Any, Literal

from session import store
from core.identity import DEFAULT_USER_ID

Role = Literal["user", "assistant"]

# Nombre max de tours gardés (user+assistant comptent chacun 1)
MAX_TURNS = int(os.getenv("CHAT_HISTORY_MAX_TURNS", "40"))


def get_history(
    session_id: str,
    *,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    if user_id is not None:
        existing = store.get(session_id)
        if existing is not None and str(existing.get("user_id") or "") != str(user_id):
            raise store.SessionForbidden("conversation d'un autre utilisateur")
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
    user_id: str | None = None,
    title: str | None = None,
    project_id: str | None = None,
    clear_project: bool = False,
) -> dict[str, Any]:
    try:
        row = store.update_meta(
            session_id,
            user_id=user_id,
            title=title,
            project_id=project_id,
            clear_project=clear_project,
        )
        if not row:
            return {"ok": False, "error": "conversation introuvable"}
        return {"ok": True, "data": row}
    except store.SessionForbidden:
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _strip_fence_once(text: str, lang: str, body: str) -> tuple[str, bool]:
    """Retire le premier fence ```lang matching body (trim)."""
    import re

    want_lang = (lang or "").strip().lower()
    want_body = (body or "").strip()
    if not want_body:
        return text, False
    re_fence = re.compile(r"```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```")
    for m in re_fence.finditer(text or ""):
        flang = (m.group(1) or "text").strip().lower() or "text"
        fbody = (m.group(2) or "").rstrip("\n").strip()
        if want_lang and flang != want_lang:
            continue
        if fbody != want_body:
            continue
        start, end = m.span()
        cleaned = ((text or "")[:start] + (text or "")[end:]).strip()
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned, True
    return text, False


def strip_artifact_from_session(
    session_id: str,
    *,
    lang: str,
    body: str,
    user_id: str = DEFAULT_USER_ID,
    clear_mail_draft: bool = False,
) -> dict[str, Any]:
    """Supprime réellement un fence de l'historique (pas un simple masquage UI)."""
    try:
        existing = store.get(session_id)
        if not existing:
            return {"ok": False, "error": "conversation introuvable"}
        if str(existing.get("user_id") or "") != str(user_id):
            return {"ok": False, "error": "accès refusé", "forbidden": True}
        turns = store.load(session_id)
        removed = 0
        new_turns: list[dict[str, Any]] = []
        for turn in turns:
            content = str(turn.get("content") or "")
            if turn.get("role") == "assistant":
                content, hit = _strip_fence_once(content, lang, body)
                if hit:
                    removed += 1
            if content.strip() or turn.get("role") == "user":
                new_turns.append({**turn, "content": content})
            elif turn.get("role") == "assistant" and not content.strip():
                # message assistant vide après strip → drop
                continue
            else:
                new_turns.append(turn)
        store.save(session_id, new_turns, user_id=user_id)
        if clear_mail_draft:
            try:
                from memory.mail_drafts import clear_draft

                clear_draft(user_id)
            except Exception:
                pass
        return {
            "ok": True,
            "removed": removed,
            "turns": new_turns,
            "data": store.get(session_id),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _replace_fence_once(
    text: str, lang: str, old_body: str, new_body: str
) -> tuple[str, bool]:
    """Remplace le premier fence ```lang matching old_body."""
    import re

    want_lang = (lang or "").strip().lower()
    want_body = (old_body or "").strip()
    if not want_body:
        return text, False
    re_fence = re.compile(r"```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```")
    for m in re_fence.finditer(text or ""):
        flang = (m.group(1) or "text").strip().lower() or "text"
        fbody = (m.group(2) or "").rstrip("\n").strip()
        if want_lang and flang != want_lang:
            continue
        if fbody != want_body:
            continue
        start, end = m.span()
        lang_out = m.group(1) or lang or "text"
        replacement = f"```{lang_out}\n{(new_body or '').rstrip()}\n```"
        updated = ((text or "")[:start] + replacement + (text or "")[end:]).strip()
        return updated, True
    return text, False


def patch_artifact_from_session(
    session_id: str,
    *,
    lang: str,
    old_body: str,
    new_body: str,
    user_id: str = DEFAULT_USER_ID,
) -> dict[str, Any]:
    """Met à jour le contenu d'un fence dans l'historique (édition Workspace)."""
    try:
        existing = store.get(session_id)
        if not existing:
            return {"ok": False, "error": "conversation introuvable"}
        if str(existing.get("user_id") or "") != str(user_id):
            return {"ok": False, "error": "accès refusé", "forbidden": True}
        turns = store.load(session_id)
        patched = 0
        new_turns: list[dict[str, Any]] = []
        for turn in turns:
            content = str(turn.get("content") or "")
            if turn.get("role") == "assistant":
                content, hit = _replace_fence_once(
                    content, lang, old_body, new_body
                )
                if hit:
                    patched += 1
            new_turns.append({**turn, "content": content})
        if patched == 0:
            return {"ok": False, "error": "fence introuvable dans l'historique"}
        store.save(session_id, new_turns, user_id=user_id)
        return {
            "ok": True,
            "patched": patched,
            "turns": new_turns,
            "data": store.get(session_id),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def clear_history(session_id: str) -> None:
    store.delete(session_id)


def delete_conversation(
    session_id: str,
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    try:
        if not store.get(session_id):
            return {"ok": False, "error": "conversation introuvable"}
        store.delete(session_id, user_id=user_id)
        return {"ok": True, "id": session_id}
    except store.SessionForbidden:
        return {"ok": False, "error": "accès refusé", "forbidden": True}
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


def get_conversation(
    session_id: str,
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    try:
        row = store.get(session_id)
        if not row:
            return {"ok": False, "error": "conversation introuvable"}
        if user_id is not None and str(row.get("user_id") or "") != str(user_id):
            return {"ok": False, "error": "accès refusé", "forbidden": True}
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
