"""Purge automatique du bruit mémoire + graphe (pas HITL).

Cible :
- pairs Neo4j AST (definit_fonction / importe / definit_methode) + test_*
- faits loop:* (journaux), clones site-offre, exploration:level2, dédup exact
"""

from __future__ import annotations

from typing import Any

from db import get_connection
from memory.consolidation import group_exact_duplicates, pick_dedup_keepers
from memory.manage import delete_fact_row
from core.identity import DEFAULT_USER_ID

SITE_OFFRE_SOURCE = "web:https://vinapol.github.io/site-offre/"
EXPLORATION_L2_SOURCE = "exploration:level2"
# Bruit auto-supprimable (sommeil) — hors exact_dedup (HITL consolidation)
NOISE_KINDS = frozenset({"loop_journal", "exploration_level2", "site_offre_dup"})
ALL_KINDS = frozenset({"loop_journal", "exploration_level2", "site_offre_dup", "exact_dedup"})
_SAMPLE_CAP = 8


def _fact_row(r) -> dict:
    return dict(r) if not isinstance(r, dict) else r


def _list_active_facts(user_id: str) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id::text AS id, content, source, confiance,
                   created_at, updated_at
            FROM facts
            WHERE user_id = %s
              AND valid_from <= CURRENT_TIMESTAMP
              AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
            ORDER BY created_at ASC
            """,
            (user_id,),
        ).fetchall()
        return [_fact_row(r) for r in (rows or [])]
    finally:
        conn.close()


def _classify_fact_deletes(facts: list[dict]) -> dict[str, list[dict]]:
    """Retourne des buckets de faits à supprimer (ids uniques)."""
    by_id: dict[str, dict] = {str(f["id"]): f for f in facts}
    marked: dict[str, str] = {}  # id -> reason

    def mark(fid: str, reason: str) -> None:
        if fid in by_id and fid not in marked:
            marked[fid] = reason

    # 1. journaux loop:*
    for f in facts:
        src = str(f.get("source") or "")
        if src.startswith("loop:"):
            mark(str(f["id"]), "loop_journal")

    # 2. exploration:level2 (snippets déjà dans snippet_store)
    for f in facts:
        if str(f.get("source") or "") == EXPLORATION_L2_SOURCE:
            mark(str(f["id"]), "exploration_level2")

    # 3. site-offre : garder 1 (plus long, puis plus récent)
    offre = [f for f in facts if str(f.get("source") or "") == SITE_OFFRE_SOURCE]
    if len(offre) > 1:

        def _offre_key(f: dict) -> tuple:
            return (
                len(str(f.get("content") or "")),
                str(f.get("updated_at") or f.get("created_at") or ""),
            )

        keeper = max(offre, key=_offre_key)
        for f in offre:
            if str(f["id"]) != str(keeper["id"]):
                mark(str(f["id"]), "site_offre_dup")

    # 4. dédup exact (hors déjà marqués : on travaille sur le reste)
    remaining = [f for f in facts if str(f["id"]) not in marked]
    for group in group_exact_duplicates(remaining):
        _keeper, losers = pick_dedup_keepers(group)
        for f in losers:
            mark(str(f["id"]), "exact_dedup")

    buckets: dict[str, list[dict]] = {
        "loop_journal": [],
        "exploration_level2": [],
        "site_offre_dup": [],
        "exact_dedup": [],
    }
    for fid, reason in marked.items():
        buckets.setdefault(reason, []).append(by_id[fid])
    return buckets


def _filter_buckets(
    buckets: dict[str, list[dict]], kinds: frozenset[str] | None
) -> dict[str, list[dict]]:
    if kinds is None:
        return buckets
    return {k: v for k, v in buckets.items() if k in kinds}


def preview_facts(
    user_id: str, *, kinds: frozenset[str] | set[str] | None = None
) -> dict[str, Any]:
    facts = _list_active_facts(user_id)
    buckets = _filter_buckets(_classify_fact_deletes(facts), frozenset(kinds) if kinds else None)
    counts = {k: len(v) for k, v in buckets.items()}
    samples = {
        k: [
            {
                "id": str(f["id"]),
                "source": f.get("source"),
                "content": (str(f.get("content") or ""))[:80],
            }
            for f in v[:_SAMPLE_CAP]
        ]
        for k, v in buckets.items()
        if v
    }
    return {
        "ok": True,
        "total_facts": len(facts),
        "would_delete": sum(counts.values()),
        "counts": counts,
        "samples": samples,
        "kinds": sorted(kinds) if kinds else sorted(ALL_KINDS),
        "_ids": [str(f["id"]) for v in buckets.values() for f in v],
    }


def _apply_fact_deletes(user_id: str, ids: list[str]) -> dict[str, Any]:
    deleted = 0
    errors: list[str] = []
    for fid in ids:
        out = delete_fact_row(user_id, fid)
        if out.get("ok"):
            deleted += 1
        else:
            errors.append(f"{fid}: {out.get('error')}")
    return {"deleted": deleted, "errors": errors[:20]}


def preview(
    user_id: str = DEFAULT_USER_ID,
    *,
    kinds: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Rapport dry-run complet (graphe + mémoire)."""
    from graph.neo4j_store import preview_noise_pairs, preview_orphan_symbols

    facts = preview_facts(user_id, kinds=kinds)
    pairs = preview_noise_pairs(user_id)
    # orphelins estimés après suppression pairs : preview actuelle + note
    orphans = preview_orphan_symbols(user_id)
    return {
        "ok": bool(facts.get("ok") and pairs.get("ok")),
        "user_id": user_id,
        "dry_run": True,
        "facts": {k: v for k, v in facts.items() if k != "_ids"},
        "graph_pairs": pairs,
        "graph_orphans": orphans,
        "error": pairs.get("error") or facts.get("error") or orphans.get("error"),
    }


def run(
    user_id: str = DEFAULT_USER_ID,
    *,
    dry_run: bool = True,
    kinds: frozenset[str] | set[str] | None = None,
    graph: bool = True,
) -> dict[str, Any]:
    """Purge auto. dry_run=True (défaut) = preview uniquement.

    kinds=None → tous les buckets ; kinds=NOISE_KINDS → sommeil (pas exact_dedup).
    graph=False → saute Neo4j (utile en step consolidation léger).
    """
    from graph.neo4j_store import purge_noise_pairs, purge_orphan_symbols

    report: dict[str, Any] = {
        "ok": True,
        "user_id": user_id,
        "dry_run": dry_run,
    }

    fact_prev = preview_facts(user_id, kinds=kinds)
    ids = list(fact_prev.pop("_ids", []) or [])
    if dry_run:
        report["facts"] = {k: v for k, v in fact_prev.items()}
        report["facts"]["deleted"] = 0
    else:
        applied = _apply_fact_deletes(user_id, ids)
        report["facts"] = {
            **{k: v for k, v in fact_prev.items()},
            "deleted": applied["deleted"],
            "errors": applied.get("errors") or [],
        }

    if not graph:
        report["graph_pairs"] = {"ok": True, "skipped": True}
        report["graph_orphans"] = {"ok": True, "skipped": True}
        return report

    pairs = purge_noise_pairs(user_id, dry_run=dry_run)
    report["graph_pairs"] = pairs
    if not pairs.get("ok"):
        report["ok"] = False
        report["error"] = pairs.get("error")

    # Orphelins après (ou preview) purge pairs
    orphans = purge_orphan_symbols(user_id, dry_run=dry_run)
    report["graph_orphans"] = orphans
    if not orphans.get("ok"):
        report["ok"] = False
        report["error"] = report.get("error") or orphans.get("error")

    return report
