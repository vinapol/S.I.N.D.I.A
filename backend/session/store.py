"""Persistance conversations (Postgres)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from db import get_connection
from core.identity import DEFAULT_USER_ID


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _select_cols() -> str:
    return "id, user_id, title, turns, project_id, created_at, updated_at"


class SessionForbidden(PermissionError):
    """Accès à une conversation appartenant à un autre utilisateur (H5)."""


def assert_owner(
    session_id: str,
    user_id: str,
    *,
    create_if_missing: bool = False,
    title: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any] | None:
    """Retourne la session si le propriétaire correspond, sinon lève.

    ``None`` seulement si absente et ``create_if_missing=False``.
    """
    existing = get(session_id)
    if existing is None:
        if not create_if_missing:
            return None
        return ensure(
            session_id,
            user_id=user_id,
            title=title,
            project_id=project_id,
        )
    owner = str(existing.get("user_id") or "")
    if owner != str(user_id or ""):
        raise SessionForbidden("conversation d'un autre utilisateur")
    return existing


def ensure(
    session_id: str,
    user_id: str = DEFAULT_USER_ID,
    title: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute(
            f"SELECT {_select_cols()} FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        if row:
            owner = str(row.get("user_id") or "")
            if owner and owner != str(user_id or ""):
                raise SessionForbidden("conversation d'un autre utilisateur")
            # Rattache au projet actif si la session n'en a pas encore
            if project_id and not row.get("project_id"):
                conn.execute(
                    """
                    UPDATE conversations
                    SET project_id = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s AND project_id IS NULL AND user_id = %s
                    """,
                    (project_id, session_id, user_id),
                )
                conn.commit()
                row = conn.execute(
                    f"SELECT {_select_cols()} FROM conversations WHERE id = %s",
                    (session_id,),
                ).fetchone()
            return _row(row)
        conn.execute(
            """
            INSERT INTO conversations (id, user_id, title, turns, project_id)
            VALUES (%s, %s, %s, '[]'::jsonb, %s)
            """,
            (
                session_id,
                user_id,
                (title or "Nouvelle conversation").strip(),
                project_id,
            ),
        )
        conn.commit()
        row = conn.execute(
            f"SELECT {_select_cols()} FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        return _row(row)
    finally:
        conn.close()


def create(
    user_id: str = DEFAULT_USER_ID,
    title: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    return ensure(
        str(uuid4()),
        user_id=user_id,
        title=title,
        project_id=project_id,
    )


def load(session_id: str) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT turns FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        if not row:
            return []
        turns = row["turns"]
        if isinstance(turns, str):
            turns = json.loads(turns)
        return list(turns or [])
    finally:
        conn.close()


def save(
    session_id: str,
    turns: list[dict[str, Any]],
    *,
    user_id: str = DEFAULT_USER_ID,
    title: str | None = None,
    project_id: str | None = None,
) -> None:
    # Ne pas écraser project_id existant si None passé au save quotidien
    existing = get(session_id)
    if existing is None:
        ensure(session_id, user_id=user_id, project_id=project_id)
        existing = get(session_id)
    else:
        owner = str(existing.get("user_id") or "")
        if owner and owner != str(user_id or ""):
            raise SessionForbidden("conversation d'un autre utilisateur")
    conn = get_connection()
    try:
        sets = ["turns = %s::jsonb", "updated_at = CURRENT_TIMESTAMP"]
        params: list[Any] = [json.dumps(turns, ensure_ascii=False)]
        if title:
            sets.append("title = %s")
            params.append(title.strip())
        # Attache seulement si encore hors projet
        if project_id and not (existing or {}).get("project_id"):
            sets.append("project_id = %s")
            params.append(project_id)
        params.extend([session_id, user_id])
        conn.execute(
            f"UPDATE conversations SET {', '.join(sets)} WHERE id = %s AND user_id = %s",
            tuple(params),
        )
        conn.commit()
    finally:
        conn.close()


def update_meta(
    session_id: str,
    *,
    user_id: str | None = None,
    title: str | None = None,
    project_id: str | None = None,
    clear_project: bool = False,
) -> dict[str, Any] | None:
    """Met à jour titre et/ou rattachement projet (renommage / attach)."""
    existing = get(session_id)
    if not existing:
        return None
    if user_id is not None and str(existing.get("user_id") or "") != str(user_id):
        raise SessionForbidden("conversation d'un autre utilisateur")
    conn = get_connection()
    try:
        sets: list[str] = ["updated_at = CURRENT_TIMESTAMP"]
        params: list[Any] = []
        if title is not None:
            sets.append("title = %s")
            params.append((title or "").strip() or "Nouvelle conversation")
        if clear_project:
            sets.append("project_id = NULL")
        elif project_id is not None:
            sets.append("project_id = %s")
            params.append(project_id)
        if len(sets) == 1:
            return existing
        params.append(session_id)
        if user_id is not None:
            params.append(user_id)
            conn.execute(
                f"UPDATE conversations SET {', '.join(sets)} WHERE id = %s AND user_id = %s",
                tuple(params),
            )
        else:
            conn.execute(
                f"UPDATE conversations SET {', '.join(sets)} WHERE id = %s",
                tuple(params),
            )
        conn.commit()
    finally:
        conn.close()
    return get(session_id)


def delete(session_id: str, *, user_id: str | None = None) -> bool:
    """Supprime la session. Si ``user_id`` fourni, refuse si propriétaire différent."""
    if user_id is not None:
        existing = get(session_id)
        if not existing:
            return False
        if str(existing.get("user_id") or "") != str(user_id):
            raise SessionForbidden("conversation d'un autre utilisateur")
    conn = get_connection()
    try:
        if user_id is not None:
            cur = conn.execute(
                "DELETE FROM conversations WHERE id = %s AND user_id = %s",
                (session_id, user_id),
            )
        else:
            cur = conn.execute(
                "DELETE FROM conversations WHERE id = %s",
                (session_id,),
            )
        conn.commit()
        return (cur.rowcount or 0) > 0 if hasattr(cur, "rowcount") else True
    finally:
        conn.close()


def list_for_user(
    user_id: str,
    limit: int = 50,
    *,
    project_id: str | None = None,
    scope: str = "base",
) -> list[dict[str, Any]]:
    """Liste exclusive :
    - scope=base (défaut) → project_id IS NULL
    - scope=project + project_id → WHERE project_id = %s
    - scope=all → toutes les conversations de l'utilisateur
    """
    conn = get_connection()
    try:
        if scope == "project" and project_id:
            rows = conn.execute(
                f"""
                SELECT {_select_cols()}
                FROM conversations
                WHERE user_id = %s
                  AND project_id::text = %s
                  AND jsonb_array_length(COALESCE(turns, '[]'::jsonb)) > 0
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (user_id, project_id, limit),
            ).fetchall()
        elif scope == "all":
            rows = conn.execute(
                f"""
                SELECT {_select_cols()}
                FROM conversations
                WHERE user_id = %s
                  AND jsonb_array_length(COALESCE(turns, '[]'::jsonb)) > 0
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT {_select_cols()}
                FROM conversations
                WHERE user_id = %s
                  AND project_id IS NULL
                  AND jsonb_array_length(COALESCE(turns, '[]'::jsonb)) > 0
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
        out = []
        for row in rows:
            item = _row(row)
            turns = item.pop("turns", [])
            preview = ""
            first_user = ""
            for t in turns:
                if t.get("role") == "user" and t.get("content"):
                    first_user = str(t["content"]).strip()
                    break
            for t in reversed(turns):
                if t.get("role") == "user" and t.get("content"):
                    preview = str(t["content"]).strip()
                    break
            from session.title_gen import fallback_title

            nice = fallback_title(first_user or preview)
            title = (item.get("title") or "").strip()
            if (
                not title
                or title == "Nouvelle conversation"
                or "https://" in title.casefold()
                or "http://" in title.casefold()
            ):
                item["title"] = nice
            item["preview"] = nice[:120]
            item["turn_count"] = len(turns)
            out.append(item)
        return out
    finally:
        conn.close()


def get(session_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            f"SELECT {_select_cols()} FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        return _row(row) if row else None
    finally:
        conn.close()


def _row(row: dict[str, Any]) -> dict[str, Any]:
    turns = row.get("turns") or []
    if isinstance(turns, str):
        turns = json.loads(turns)
    pid = row.get("project_id")
    return {
        "id": str(row["id"]),
        "user_id": row["user_id"],
        "title": row["title"],
        "turns": list(turns),
        "project_id": str(pid) if pid else None,
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }
