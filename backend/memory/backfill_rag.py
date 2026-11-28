"""Indexe dans Qdrant tous les faits SQL existants.

Usage (depuis sindia/backend) :
  PYTHONPATH=. python -m memory.backfill_rag
"""

from __future__ import annotations

from db import get_connection
from memory.qdrant_store import upsert_fact
from core.identity import DEFAULT_USER_ID


def main() -> None:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, content, tags, user_id FROM facts ORDER BY created_at"
        ).fetchall()
    finally:
        conn.close()

    ok, fail = 0, 0
    for row in rows:
        try:
            upsert_fact(
                fact_id=row["id"],
                content=row["content"],
                user_id=row["user_id"] or DEFAULT_USER_ID,
                tags=list(row["tags"] or []),
            )
            ok += 1
            print(f"OK  {row['id']}  {row['content'][:60]!r}")
        except Exception as e:
            fail += 1
            print(f"FAIL {row['id']}: {e}")

    print(f"\nDone: {ok} indexed, {fail} failed, {len(rows)} total")


if __name__ == "__main__":
    main()
