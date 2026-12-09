"""Portée LLM : projet de la conversation (serveur), pas le claim client.

Posé dans ``dispatch`` ; lu par ``is_remote_provider`` / ``client_for`` /
``ollama_chat`` pour forcer Ollama sur tout le graphe d'appels, pas seulement
le chitchat.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any, Iterator

# (bound, project_id) — bound=True même si project_id is None (conversation sans projet)
_CONV_PROJECT: ContextVar[tuple[bool, str | None]] = ContextVar(
    "sindia_conv_project",
    default=(False, None),
)


def set_conversation_project(project_id: str | None) -> Token[tuple[bool, str | None]]:
    pid = (project_id or "").strip() or None
    return _CONV_PROJECT.set((True, pid))


def reset_conversation_project(token: Token[tuple[bool, str | None]]) -> None:
    _CONV_PROJECT.reset(token)


def conversation_project_bound() -> bool:
    return bool(_CONV_PROJECT.get()[0])


def peek_conversation_project_id() -> str | None:
    """``project_id`` serveur si la portée est posée, sinon ``None``."""
    bound, pid = _CONV_PROJECT.get()
    if not bound:
        return None
    return pid


def resolved_project_id(explicit: str | None = None) -> str | None:
    """Priorité : ContextVar dispatch (vérité serveur) > argument explicite.

    L'argument client / payload est ignoré dès qu'une portée conversation est active.
    """
    bound, pid = _CONV_PROJECT.get()
    if bound:
        return pid
    return (explicit or "").strip() or None


def project_id_from_session(
    user_id: str,
    session_id: str | None,
) -> str | None:
    """Lit ``conversations.project_id`` pour le propriétaire ; ignore le client."""
    sid = (session_id or "").strip()
    if not sid or not user_id:
        return None
    try:
        from session import store as session_store

        row = session_store.get(sid)
    except Exception:
        return None
    if not row:
        return None
    if str(row.get("user_id") or "") != str(user_id):
        return None
    raw = row.get("project_id")
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


@contextmanager
def conversation_llm_scope(
    user_id: str,
    session_id: str | None,
) -> Iterator[str | None]:
    """Lie le projet conversation pour toute la durée du ``dispatch``."""
    pid = project_id_from_session(user_id, session_id)
    token = set_conversation_project(pid)
    try:
        yield pid
    finally:
        reset_conversation_project(token)
