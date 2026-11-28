"""Challenges dérivés des patterns N1 du projet actif + bench nightly."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_BENCH_FILE = _BACKEND / "data" / "code_bench.json"


def derive_from_project(user_id: str = DEFAULT_USER_ID, *, limit: int = 5) -> dict[str, Any]:
    """Crée des challenges sandbox à partir de signatures vues en faits code du projet."""
    from db import get_connection
    from session.projects import get_active_project
    from exploration.code_challenges import ensure_schema

    proj = get_active_project(user_id)
    if not proj:
        return {"ok": False, "error": "aucun projet actif", "created": 0}

    tag = f"project:{proj['id']}"
    conn = get_connection()
    created = 0
    try:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT content FROM facts
            WHERE user_id = %s
              AND (source ILIKE 'code:%%' OR %s = ANY(tags))
            ORDER BY created_at DESC
            LIMIT 200
            """,
            (user_id, tag),
        ).fetchall()
        names: list[str] = []
        for r in rows:
            content = r["content"] if isinstance(r, dict) else r[0]
            # [foo] ou def foo(
            for m in re.finditer(r"\[([a-zA-Z_][\w]*)\]", content or ""):
                names.append(m.group(1))
            for m in re.finditer(r"\bdef\s+([a-zA-Z_][\w]*)\s*\(", content or ""):
                names.append(m.group(1))
            for m in re.finditer(r"\bfunction\s+([a-zA-Z_][\w]*)\s*\(", content or ""):
                names.append(m.group(1))

        top = [n for n, _ in Counter(names).most_common(limit * 2)]
        for name in top:
            if name in ("__init__", "main", "test", "self"):
                continue
            slug = f"derived-{proj['id'][:8]}-{name.lower()}"[:80]
            exists = conn.execute(
                "SELECT 1 FROM code_challenges WHERE slug = %s", (slug,)
            ).fetchone()
            if exists:
                continue
            desc = (
                f"Réécris une fonction `{name}(*args, **kwargs)` inspirée du projet "
                f"{proj['name']}. Pour ce challenge sandbox, implémente une version "
                f"qui retourne le nombre d'arguments positionnels reçus."
            )
            assertions = (
                f"assert {name}(1, 2, 3) == 3\n"
                f"assert {name}() == 0\n"
                f"assert {name}('a') == 1"
            )
            conn.execute(
                """
                INSERT INTO code_challenges
                    (sujet, description, assertions, difficulte, statut,
                     langage, pack, slug, project_agnostic, tags, source_project_id)
                VALUES (%s, %s, %s, 3, 'pending', 'python', 'derived', %s, FALSE, %s, %s::uuid)
                """,
                (
                    "derived",
                    desc,
                    assertions,
                    slug,
                    ["derived", f"project:{proj['id']}"],
                    proj["id"],
                ),
            )
            created += 1
            if created >= limit:
                break
        conn.commit()
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc), "created": created}
    finally:
        conn.close()
    return {"ok": True, "created": created, "project_id": proj["id"]}


def run_bench(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Agrège taux passed par langage/sujet (snapshots nightly)."""
    from db import get_connection

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT langage, sujet, verdict, COUNT(*) AS n
            FROM code_snippets
            WHERE user_id = %s
            GROUP BY langage, sujet, verdict
            """,
            (user_id,),
        ).fetchall()
        by: dict[str, dict[str, int]] = {}
        for r in rows:
            lang = r["langage"] if isinstance(r, dict) else r[0]
            sujet = r["sujet"] if isinstance(r, dict) else r[1]
            verdict = r["verdict"] if isinstance(r, dict) else r[2]
            n = int(r["n"] if isinstance(r, dict) else r[3])
            key = f"{lang}:{sujet}"
            by.setdefault(key, {"passed": 0, "failed": 0, "skipped": 0, "total": 0})
            by[key][verdict] = by[key].get(verdict, 0) + n
            by[key]["total"] += n

        rates = {}
        for k, v in by.items():
            total = v["total"] or 1
            rates[k] = {
                **v,
                "pass_rate": round(v.get("passed", 0) / total, 3),
            }

        # challenges SQL
        ch = conn.execute(
            """
            SELECT langage, difficulte, statut, COUNT(*) AS n
            FROM code_challenges
            GROUP BY langage, difficulte, statut
            """
        ).fetchall()
        challenges = [
            {
                "langage": r["langage"] if isinstance(r, dict) else r[0],
                "difficulte": r["difficulte"] if isinstance(r, dict) else r[1],
                "statut": r["statut"] if isinstance(r, dict) else r[2],
                "n": int(r["n"] if isinstance(r, dict) else r[3]),
            }
            for r in ch
        ]
    finally:
        conn.close()

    snapshot = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "snippet_rates": rates,
        "challenges": challenges,
    }
    hist: list[Any] = []
    if _BENCH_FILE.exists():
        try:
            hist = json.loads(_BENCH_FILE.read_text(encoding="utf-8"))
            if not isinstance(hist, list):
                hist = []
        except Exception:
            hist = []
    hist.append(snapshot)
    _BENCH_FILE.parent.mkdir(parents=True, exist_ok=True)
    _BENCH_FILE.write_text(
        json.dumps(hist[-60:], indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # alerte régression simple vs snapshot précédent
    alert = None
    if len(hist) >= 2:
        prev = hist[-2].get("snippet_rates") or {}
        for k, v in rates.items():
            if k in prev and prev[k].get("pass_rate", 0) - v["pass_rate"] >= 0.25:
                alert = f"Régression {k}: {prev[k]['pass_rate']} → {v['pass_rate']}"
                break

    return {"ok": True, "snapshot": snapshot, "alert": alert}
