"""Persistance conversations (Postgres)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from db import get_connection


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def ensure(session_id: str, user_id: str = "moise", title: str | None = None) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, user_id, title, turns, created_at, updated_at FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        if row:
            return _row(row)
        conn.execute(
            """
            INSERT INTO conversations (id, user_id, title, turns)
            VALUES (%s, %s, %s, '[]'::jsonb)
            """,
            (session_id, user_id, (title or "Nouvelle conversation").strip()),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, user_id, title, turns, created_at, updated_at FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        return _row(row)
    finally:
        conn.close()


def create(user_id: str = "moise", title: str | None = None) -> dict[str, Any]:
    return ensure(str(uuid4()), user_id=user_id, title=title)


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
    user_id: str = "moise",
    title: str | None = None,
) -> None:
    ensure(session_id, user_id=user_id)
    conn = get_connection()
    try:
        if title:
            conn.execute(
                """
                UPDATE conversations
                SET turns = %s::jsonb,
                    title = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (json.dumps(turns, ensure_ascii=False), title.strip(), session_id),
            )
        else:
            conn.execute(
                """
                UPDATE conversations
                SET turns = %s::jsonb,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (json.dumps(turns, ensure_ascii=False), session_id),
            )
        conn.commit()
    finally:
        conn.close()


def delete(session_id: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM conversations WHERE id = %s", (session_id,))
        conn.commit()
    finally:
        conn.close()


def list_for_user(user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, title, turns, created_at, updated_at
            FROM conversations
            WHERE user_id = %s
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
            for t in reversed(turns):
                if t.get("role") == "user" and t.get("content"):
                    preview = str(t["content"]).strip()
                    break
            item["preview"] = preview[:120]
            item["turn_count"] = len(turns)
            out.append(item)
        return out
    finally:
        conn.close()


def get(session_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, user_id, title, turns, created_at, updated_at FROM conversations WHERE id = %s",
            (session_id,),
        ).fetchone()
        return _row(row) if row else None
    finally:
        conn.close()


def _row(row: dict[str, Any]) -> dict[str, Any]:
    turns = row.get("turns") or []
    if isinstance(turns, str):
        turns = json.loads(turns)
    return {
        "id": str(row["id"]),
        "user_id": row["user_id"],
        "title": row["title"],
        "turns": list(turns),
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }
