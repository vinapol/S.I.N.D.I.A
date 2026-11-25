"""Gestionnaire d'exercices de code (Niveau 2) — source de vérité SQL.

Charge les packs JSON sous exploration/curriculum/ dans `code_challenges`,
ordonne par difficulté, et expose pending / mark / stats.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_CURRICULUM_DIR = Path(__file__).resolve().parent / "curriculum"
_PACK_FILES = ("python_pack.json", "react_pack.json")

_MASTERY_THRESHOLD = float(os.getenv("CODE_MASTERY_THRESHOLD", "0.70"))
_SCHEMA_READY = False


def _row_to_challenge(row: Any) -> dict[str, Any]:
    if isinstance(row, dict):
        tags = row.get("tags") or []
        if not isinstance(tags, list):
            tags = list(tags) if tags else []
        return {
            "id": str(row["id"]),
            "slug": row.get("slug"),
            "sujet": row["sujet"],
            "description": row["description"],
            "assertions": row["assertions"],
            "difficulte": int(row.get("difficulte") or 1),
            "langage": row.get("langage") or "python",
            "pack": row.get("pack") or "builtin",
            "statut": row.get("statut") or "pending",
            "tentatives": int(row.get("tentatives") or 0),
            "snippet_id": str(row["snippet_id"]) if row.get("snippet_id") else None,
            "tags": tags,
            "project_agnostic": bool(row.get("project_agnostic", True)),
        }
    return {
        "id": str(row[0]),
        "sujet": row[1],
        "description": row[2],
        "assertions": row[3],
        "difficulte": int(row[4]),
        "statut": row[5],
        "tentatives": int(row[6] or 0),
        "snippet_id": str(row[7]) if row[7] else None,
        "langage": "python",
        "pack": "builtin",
        "tags": [],
        "slug": None,
        "project_agnostic": True,
    }


def _load_pack_dicts() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name in _PACK_FILES:
        path = _CURRICULUM_DIR / name
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            items.extend(data)
    return items


def ensure_schema(conn: Any) -> None:
    """Applique les colonnes / tables 0015 si absentes (idempotent, 1×/process)."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    # Une seule transaction courte ; évite les ALTER en boucle qui lockent Postgres
    try:
        conn.execute(
            """
            ALTER TABLE code_challenges
                ADD COLUMN IF NOT EXISTS langage TEXT NOT NULL DEFAULT 'python'
            """
        )
        conn.execute(
            "ALTER TABLE code_challenges ADD COLUMN IF NOT EXISTS pack TEXT NOT NULL DEFAULT 'builtin'"
        )
        conn.execute(
            "ALTER TABLE code_challenges ADD COLUMN IF NOT EXISTS slug TEXT"
        )
        conn.execute(
            "ALTER TABLE code_challenges ADD COLUMN IF NOT EXISTS project_agnostic BOOLEAN NOT NULL DEFAULT TRUE"
        )
        conn.execute(
            "ALTER TABLE code_challenges ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}'"
        )
        conn.execute(
            "ALTER TABLE code_challenges ADD COLUMN IF NOT EXISTS source_project_id UUID"
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_code_challenges_slug
                ON code_challenges (slug) WHERE slug IS NOT NULL
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS code_challenge_daily (
                user_id TEXT NOT NULL,
                day DATE NOT NULL DEFAULT CURRENT_DATE,
                count INT NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS code_projects (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                root_path TEXT NOT NULL,
                stack TEXT NOT NULL DEFAULT 'fullstack'
                    CHECK (stack IN ('python', 'react', 'fullstack')),
                targets TEXT[] NOT NULL DEFAULT '{}',
                test_cmd TEXT,
                lint_cmd TEXT,
                ignore_globs TEXT[] NOT NULL DEFAULT '{}',
                active BOOLEAN NOT NULL DEFAULT FALSE,
                remote_provider TEXT
                    CHECK (remote_provider IS NULL OR remote_provider IN ('github', 'gitlab')),
                remote_url TEXT,
                default_branch TEXT NOT NULL DEFAULT 'main',
                clone_path TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_code_projects_user ON code_projects (user_id)"
        )
        # 0019 — projets unifiés pro/code (idempotent)
        conn.execute(
            "ALTER TABLE code_projects ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'code'"
        )
        conn.execute(
            "ALTER TABLE code_projects ADD COLUMN IF NOT EXISTS description TEXT"
        )
        conn.execute(
            "ALTER TABLE code_projects ALTER COLUMN root_path DROP NOT NULL"
        )
        conn.execute(
            "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS project_id UUID"
        )
        conn.commit()
        _SCHEMA_READY = True
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise


def seed_curriculum(*, force: bool = False) -> dict[str, Any]:
    """Upsert tous les packs curriculum dans SQL. Idempotent via slug."""
    from db import get_connection

    packs = _load_pack_dicts()
    if not packs:
        return {"ok": False, "error": "aucun pack curriculum", "inserted": 0, "updated": 0}

    conn = get_connection()
    inserted = updated = 0
    try:
        ensure_schema(conn)
        for item in packs:
            slug = item.get("slug")
            if not slug:
                continue
            tags = item.get("tags") or []
            row = conn.execute(
                "SELECT id::text AS id FROM code_challenges WHERE slug = %s",
                (slug,),
            ).fetchone()
            if row and not force:
                continue
            if row:
                conn.execute(
                    """
                    UPDATE code_challenges SET
                        sujet = %s, description = %s, assertions = %s,
                        difficulte = %s, langage = %s, pack = %s,
                        project_agnostic = %s, tags = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE slug = %s
                    """,
                    (
                        item["sujet"],
                        item["description"],
                        item["assertions"],
                        int(item.get("difficulte") or 1),
                        item.get("langage") or "python",
                        item.get("pack") or "builtin",
                        bool(item.get("project_agnostic", True)),
                        tags,
                        slug,
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO code_challenges
                        (sujet, description, assertions, difficulte, statut,
                         langage, pack, slug, project_agnostic, tags)
                    VALUES (%s, %s, %s, %s, 'pending', %s, %s, %s, %s, %s)
                    """,
                    (
                        item["sujet"],
                        item["description"],
                        item["assertions"],
                        int(item.get("difficulte") or 1),
                        item.get("langage") or "python",
                        item.get("pack") or "builtin",
                        slug,
                        bool(item.get("project_agnostic", True)),
                        tags,
                    ),
                )
                inserted += 1
        conn.commit()
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc), "inserted": inserted, "updated": updated}
    finally:
        conn.close()
    return {"ok": True, "inserted": inserted, "updated": updated, "packs": len(packs)}


def get_all_challenges(
    *,
    langage: str | None = None,
    include_done: bool = True,
) -> list[dict]:
    """Liste SQL ordonnée par difficulté puis sujet."""
    from db import get_connection

    conn = get_connection()
    try:
        ensure_schema(conn)
        # seed lazy si table vide
        n = conn.execute("SELECT COUNT(*) AS n FROM code_challenges").fetchone()
        count = n["n"] if isinstance(n, dict) else n[0]
        if count == 0:
            conn.close()
            seed_curriculum()
            conn = get_connection()
            ensure_schema(conn)

        sql = """
            SELECT id::text AS id, sujet, description, assertions, difficulte,
                   statut, tentatives, snippet_id::text AS snippet_id,
                   langage, pack, slug, project_agnostic, tags
            FROM code_challenges
        """
        params: list[Any] = []
        clauses: list[str] = []
        if langage:
            clauses.append("langage = %s")
            params.append(langage)
        if not include_done:
            clauses.append("statut = 'pending'")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY difficulte ASC, sujet ASC, slug ASC NULLS LAST"
        rows = conn.execute(sql, params).fetchall()
        return [_row_to_challenge(r) for r in rows]
    except Exception:
        # Fallback packs JSON (tests sans DB)
        items = _load_pack_dicts()
        out = []
        for i, it in enumerate(items):
            if langage and it.get("langage") != langage:
                continue
            out.append(
                {
                    "id": it.get("slug") or str(i),
                    "slug": it.get("slug"),
                    "sujet": it["sujet"],
                    "description": it["description"],
                    "assertions": it["assertions"],
                    "difficulte": int(it.get("difficulte") or 1),
                    "langage": it.get("langage") or "python",
                    "pack": it.get("pack") or "builtin",
                    "statut": "pending",
                    "tentatives": 0,
                    "snippet_id": None,
                    "tags": it.get("tags") or [],
                    "project_agnostic": True,
                }
            )
        return sorted(out, key=lambda c: (c["difficulte"], c["sujet"]))
    finally:
        try:
            conn.close()
        except Exception:
            pass


def get_pending_challenges(
    *,
    langage: str | None = None,
    max_difficulte: int | None = None,
) -> list[dict]:
    """Pending filtrés, difficulté plafonnée pour progression."""
    all_c = get_all_challenges(langage=langage, include_done=True)
    pending = [c for c in all_c if c.get("statut") == "pending"]
    if max_difficulte is not None:
        pending = [c for c in pending if c["difficulte"] <= max_difficulte]
    return pending


def current_max_difficulte(langage: str | None = None) -> int:
    """Palier max autorisé : 1 + si taux réussite palier courant >= seuil."""
    all_c = get_all_challenges(langage=langage)
    if not all_c:
        return 1
    by_d: dict[int, list[dict]] = {}
    for c in all_c:
        by_d.setdefault(c["difficulte"], []).append(c)
    allowed = 1
    for d in sorted(by_d):
        group = by_d[d]
        done = [c for c in group if c["statut"] in ("passed", "failed", "skipped")]
        if not done:
            return allowed
        passed = sum(1 for c in done if c["statut"] == "passed")
        rate = passed / len(done)
        if rate >= _MASTERY_THRESHOLD or len(done) >= len(group):
            allowed = max(allowed, d + 1)
        else:
            return max(allowed, d)
    return min(allowed, 5)


def mark_challenge(
    challenge_id: str,
    *,
    statut: str,
    tentatives: int = 0,
    snippet_id: str | None = None,
) -> dict[str, Any]:
    if statut not in ("pending", "passed", "failed", "skipped"):
        return {"ok": False, "error": "statut invalide"}
    from db import get_connection

    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE code_challenges
            SET statut = %s,
                tentatives = %s,
                snippet_id = COALESCE(%s::uuid, snippet_id),
                updated_at = CURRENT_TIMESTAMP
            WHERE id::text = %s
            RETURNING id::text AS id
            """,
            (statut, tentatives, snippet_id, challenge_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "challenge introuvable"}
        return {"ok": True, "id": row["id"] if isinstance(row, dict) else row[0]}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def reset_challenge_statuses() -> dict[str, Any]:
    """Remet tous les challenges à pending (conserve snippets)."""
    from db import get_connection

    conn = get_connection()
    try:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE code_challenges
            SET statut = 'pending', tentatives = 0, snippet_id = NULL,
                updated_at = CURRENT_TIMESTAMP
            """
        )
        conn.commit()
        return {"ok": True}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def bump_daily_count(user_id: str) -> int:
    from db import get_connection

    conn = get_connection()
    try:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO code_challenge_daily (user_id, day, count)
            VALUES (%s, CURRENT_DATE, 1)
            ON CONFLICT (user_id, day)
            DO UPDATE SET count = code_challenge_daily.count + 1
            """,
            (user_id,),
        )
        row = conn.execute(
            """
            SELECT count FROM code_challenge_daily
            WHERE user_id = %s AND day = CURRENT_DATE
            """,
            (user_id,),
        ).fetchone()
        conn.commit()
        return int(row["count"] if isinstance(row, dict) else row[0])
    except Exception:
        conn.rollback()
        return 0
    finally:
        conn.close()


def get_daily_count(user_id: str) -> int:
    from db import get_connection

    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT count FROM code_challenge_daily
            WHERE user_id = %s AND day = CURRENT_DATE
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return 0
        return int(row["count"] if isinstance(row, dict) else row[0])
    except Exception:
        return 0
    finally:
        conn.close()


def challenges_summary() -> dict:
    all_c = get_all_challenges()
    return {
        "total": len(all_c),
        "pending": sum(1 for c in all_c if c["statut"] == "pending"),
        "passed": sum(1 for c in all_c if c["statut"] == "passed"),
        "failed": sum(1 for c in all_c if c["statut"] == "failed"),
        "skipped": sum(1 for c in all_c if c["statut"] == "skipped"),
        "max_difficulte": current_max_difficulte(),
    }


# Compat tests legacy
BUILTIN_CHALLENGES: list[dict[str, Any]] = []
