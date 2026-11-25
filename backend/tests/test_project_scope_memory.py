"""Projet pro : tags mémoire project:<id> sur remember / mail."""

from __future__ import annotations

from uuid import uuid4

from core.replies import prepare_args
from memory.create_memory import create_memory


def test_create_memory_accepts_project_tag():
    uid = f"proj-mem-{uuid4().hex[:8]}"
    pid = str(uuid4())
    out = create_memory(
        content="Offre site WordPress 300 € pour client X",
        tags=["offre", f"project:{pid}"],
        user_id=uid,
        source="test",
    )
    assert out.get("ok"), out
    tags = out.get("tags") or out.get("data", {}).get("tags") or []
    # create_memory returns fact fields at top level
    if not tags and "data" not in out:
        from db import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT tags FROM facts WHERE user_id = %s ORDER BY created_at DESC LIMIT 1",
                (uid,),
            ).fetchone()
            tags = list(row["tags"] or [])
        finally:
            conn.close()
    assert f"project:{pid}" in tags

    from db import get_connection

    conn = get_connection()
    try:
        conn.execute("DELETE FROM facts WHERE user_id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()


def test_prepare_args_create_memory_keeps_tags():
    a = prepare_args(
        "create_memory",
        {
            "user_id": "moise",
            "content": "x",
            "tags": ["a", "project:abc"],
        },
    )
    assert "project:abc" in (a.get("tags") or [])
