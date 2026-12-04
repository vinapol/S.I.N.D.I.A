"""Phase 10 — Consolidation (« sommeil »).

Job déterministe : déduplication (HITL), fusions de symboles non canoniques
(HITL), généralisations → relation_candidates (HITL existant), érosion lente
de la confiance des règles jamais vérifiées (automatique, soft).

Rien n'est détruit sans validation humaine (sauf l'érosion de confiance /
désactivation soft d'une règle).
"""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.relations_store import norm_symbol
from db import get_connection
from memory.relations_candidates import extract_candidates
from core.identity import DEFAULT_USER_ID

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR = _BACKEND_DIR / "data"
_STATE_FILE = _DATA_DIR / "consolidation_state.json"

# Seuils (env)
MIN_SUPPORT = int(os.getenv("CONSOLIDATION_MIN_SUPPORT", "3"))
ERODE_DELTA = float(os.getenv("CONSOLIDATION_ERODE_DELTA", "0.02"))
ERODE_FLOOR = float(os.getenv("CONSOLIDATION_ERODE_FLOOR", "0.10"))
ERODE_DAYS = int(os.getenv("CONSOLIDATION_ERODE_DAYS", "7"))
# Cadence idle par défaut (15 min) — évite de concurrencer le chat
INTERVAL_S = int(os.getenv("CONSOLIDATION_INTERVAL_S", "900"))
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)
AUTO_START = os.getenv("CONSOLIDATION_AUTO_START", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
# Purge bruit L2/loop pendant le sommeil (exact_dedup reste HITL)
PURGE_ON_STEP = os.getenv("CONSOLIDATION_PURGE", "1").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
PURGE_GRAPH = os.getenv("CONSOLIDATION_PURGE_GRAPH", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state() -> dict:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _STATE_FILE.exists():
        try:
            return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "active": False,
        "interval_s": INTERVAL_S,
        "user_id": DEFAULT_USER,
        "last_run": None,
        "totals": {
            "dedup_proposes": 0,
            "merge_proposes": 0,
            "generalizations": 0,
            "rules_eroded": 0,
            "rules_deactivated": 0,
        },
        "history": [],
    }


def _save_state(state: dict) -> None:
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(
            json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def normalize_fact_key(content: str) -> str:
    """Clé de dédup : whitespace compressé + casefold."""
    return " ".join((content or "").strip().casefold().split())


def group_exact_duplicates(facts: list[dict]) -> list[list[dict]]:
    """Regroupe les faits actifs de contenu équivalent (clé normalisée)."""
    buckets: dict[str, list[dict]] = defaultdict(list)
    for f in facts:
        key = normalize_fact_key(str(f.get("content") or ""))
        if not key:
            continue
        buckets[key].append(f)
    return [g for g in buckets.values() if len(g) > 1]


def pick_dedup_keepers(group: list[dict]) -> tuple[dict, list[dict]]:
    """Garde le plus confiant, puis le plus récent ; le reste est perdant."""

    def _ts(f: dict) -> str:
        return str(f.get("updated_at") or f.get("created_at") or "")

    ordered = sorted(
        group,
        key=lambda f: (float(f.get("confiance") or 0.0), _ts(f)),
        reverse=True,
    )
    return ordered[0], ordered[1:]


def count_relation_supports(facts: list[dict]) -> Counter:
    """Compte les signatures relation extraites sur un corpus de faits."""
    c: Counter = Counter()
    for f in facts:
        for cand in extract_candidates(str(f.get("content") or "")):
            key = (
                cand["kind"],
                cand["gauche"],
                cand.get("rel") or "",
                cand["droite"],
            )
            c[key] += 1
    return c


def noncanonical_symbols(symbols: set[str]) -> list[tuple[str, str]]:
    """Symboles stockés qui ne sont pas déjà sous forme norm_symbol."""
    out: list[tuple[str, str]] = []
    for s in symbols:
        if not s:
            continue
        canon = norm_symbol(s)
        if canon and canon != s:
            out.append((s, canon))
    return out


def _collect_graph_symbols(user_id: str) -> set[str]:
    from core.relations_graph import get_full_graph

    g = get_full_graph(user_id)
    syms: set[str] = set()
    for child, parent in g.get("subsets") or []:
        syms.add(child)
        syms.add(parent)
    for el, sn in g.get("instances") or []:
        syms.add(el)
        syms.add(sn)
    for rel, left, right in g.get("pairs") or []:
        syms.add(rel)
        syms.add(left)
        syms.add(right)
    for name, domain, codomain in g.get("decls") or []:
        syms.add(name)
        if domain:
            syms.add(domain)
        if codomain:
            syms.add(codomain)
    return {s for s in syms if isinstance(s, str) and s}


def _insert_proposal(
    conn,
    user_id: str,
    kind: str,
    fingerprint: str,
    payload: dict,
) -> str | None:
    try:
        row = conn.execute(
            """
            INSERT INTO consolidation_proposals
                (user_id, kind, fingerprint, payload, statut, source)
            VALUES (%s, %s, %s, %s::jsonb, 'pending', 'consolidation')
            ON CONFLICT (user_id, fingerprint) DO NOTHING
            RETURNING id::text AS id
            """,
            (user_id, kind, fingerprint, json.dumps(payload, ensure_ascii=False)),
        ).fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return str(row.get("id"))
        return str(row[0])
    except Exception:
        return None


def _propose_dedups(conn, user_id: str, facts: list[dict]) -> int:
    n = 0
    for group in group_exact_duplicates(facts):
        keeper, losers = pick_dedup_keepers(group)
        loser_ids = [str(f["id"]) for f in losers]
        fingerprint = "dedup:" + normalize_fact_key(str(keeper.get("content") or ""))
        payload = {
            "keep_id": str(keeper["id"]),
            "retract_ids": loser_ids,
            "content": keeper.get("content"),
            "n_dupes": len(group),
        }
        if _insert_proposal(conn, user_id, "dedup_retract", fingerprint, payload):
            n += 1
    return n


def _propose_merges(conn, user_id: str) -> int:
    n = 0
    try:
        symbols = _collect_graph_symbols(user_id)
    except Exception:
        return 0
    for ancien, nouveau in noncanonical_symbols(symbols):
        fingerprint = f"merge:{ancien}->{nouveau}"
        payload = {"ancien": ancien, "nouveau": nouveau}
        if _insert_proposal(conn, user_id, "symbol_merge", fingerprint, payload):
            n += 1
    return n


def _propose_generalizations(conn, user_id: str, facts: list[dict]) -> int:
    """X⊆Y / instances vus ≥ MIN_SUPPORT → candidate relation pending."""
    supports = count_relation_supports(facts)
    n = 0
    for (kind, gauche, rel, droite), count in supports.items():
        if count < MIN_SUPPORT:
            continue
        try:
            row = conn.execute(
                """
                INSERT INTO relation_candidates
                    (user_id, kind, gauche, rel, droite, fact_id, source)
                VALUES (%s, %s, %s, %s, %s, NULL, %s)
                ON CONFLICT (user_id, kind, gauche, rel, droite, statut)
                DO NOTHING
                RETURNING id
                """,
                (
                    user_id,
                    kind,
                    gauche,
                    rel,
                    droite,
                    f"consolidation:generalize:{count}",
                ),
            ).fetchone()
            if row:
                n += 1
        except Exception:
            continue
    return n


def _erode_unverified_rules(conn, user_id: str) -> tuple[int, int]:
    """Érode la confiance des règles actives sans verdict depuis ERODE_DAYS.

    Soft : baisse confiance ; désactive si sous ERODE_FLOOR. Pas de DELETE.
    """
    eroded = 0
    deactivated = 0
    try:
        rows = conn.execute(
            """
            SELECT r.id::text AS id, r.confiance
            FROM causal_rules r
            WHERE r.user_id = %s AND r.active = TRUE
              AND NOT EXISTS (
                SELECT 1 FROM predictions p
                WHERE p.rule_id = r.id
                  AND p.verdict IS NOT NULL
                  AND p.verifie_at >= CURRENT_TIMESTAMP - (%s || ' days')::interval
              )
              AND r.created_at < CURRENT_TIMESTAMP - (%s || ' days')::interval
            """,
            (user_id, str(ERODE_DAYS), str(ERODE_DAYS)),
        ).fetchall()
    except Exception:
        return 0, 0

    for r in rows or []:
        rid = r["id"] if isinstance(r, dict) else r[0]
        conf = float(r["confiance"] if isinstance(r, dict) else r[1])
        new_conf = max(0.0, round(conf - ERODE_DELTA, 4))
        active = new_conf >= ERODE_FLOOR
        try:
            conn.execute(
                """
                UPDATE causal_rules
                SET confiance = %s, active = %s
                WHERE id = %s AND user_id = %s
                """,
                (new_conf, active, rid, user_id),
            )
            eroded += 1
            if not active:
                deactivated += 1
        except Exception:
            continue
    return eroded, deactivated


def step(user_id: str | None = None) -> dict[str, Any]:
    """Un tour de consolidation (déterministe)."""
    state = _load_state()
    uid = user_id or state.get("user_id") or DEFAULT_USER
    report = {
        "ok": True,
        "user_id": uid,
        "dedup_proposes": 0,
        "merge_proposes": 0,
        "generalizations": 0,
        "rules_eroded": 0,
        "rules_deactivated": 0,
        "at": _now_iso(),
    }

    conn = get_connection()
    try:
        facts = conn.execute(
            """
            SELECT id::text AS id, content, confiance, created_at, updated_at
            FROM facts
            WHERE user_id = %s
              AND valid_from <= CURRENT_TIMESTAMP
              AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
            ORDER BY created_at ASC
            LIMIT 5000
            """,
            (uid,),
        ).fetchall()
        facts = [dict(f) if not isinstance(f, dict) else f for f in (facts or [])]

        report["dedup_proposes"] = _propose_dedups(conn, uid, facts)
        report["merge_proposes"] = _propose_merges(conn, uid)
        report["generalizations"] = _propose_generalizations(conn, uid, facts)
        eroded, deactivated = _erode_unverified_rules(conn, uid)
        report["rules_eroded"] = eroded
        report["rules_deactivated"] = deactivated
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        report["ok"] = False
        report["error"] = str(exc)
        return report
    finally:
        conn.close()

    # Phase 13 — balayage auto-accept après généralisations
    try:
        from memory.auto_accept import sweep as auto_sweep

        auto = auto_sweep(uid)
        report["auto_relations"] = int(auto.get("relations_count") or 0)
        report["auto_causals"] = int(auto.get("causals_count") or 0)
    except Exception:
        report["auto_relations"] = 0
        report["auto_causals"] = 0

    # Phase 4 puissance — purge bruit exploration/L2 (pas exact_dedup)
    report["purge_deleted"] = 0
    if PURGE_ON_STEP:
        try:
            from memory.purge import NOISE_KINDS, run as purge_run

            purged = purge_run(
                uid,
                dry_run=False,
                kinds=NOISE_KINDS,
                graph=PURGE_GRAPH,
            )
            report["purge_deleted"] = int(
                (purged.get("facts") or {}).get("deleted") or 0
            )
            report["purge_ok"] = bool(purged.get("ok"))
            if purged.get("error"):
                report["purge_error"] = str(purged["error"])
        except Exception as exc:
            report["purge_ok"] = False
            report["purge_error"] = str(exc)

    # Ancrage faits orphelins → graphe (source de vérité)
    report["backfill_linked"] = 0
    report["ungrounded_facts"] = 0
    try:
        from memory.fact_graph_links import (
            backfill_ungrounded,
            count_ungrounded,
            links_by_via,
        )

        bf = backfill_ungrounded(uid, limit=80, dry_run=False)
        report["backfill_linked"] = int(bf.get("linked") or 0)
        report["backfill_ok"] = bool(bf.get("ok"))
        if bf.get("error"):
            report["backfill_error"] = str(bf["error"])
        report["ungrounded_facts"] = int(
            bf.get("ungrounded_left")
            if bf.get("ungrounded_left") is not None
            else count_ungrounded(uid)
        )
        report["links_by_via"] = links_by_via(uid)
    except Exception as exc:
        report["backfill_ok"] = False
        report["backfill_error"] = str(exc)

    totals = state.setdefault("totals", {})
    for k in (
        "dedup_proposes",
        "merge_proposes",
        "generalizations",
        "rules_eroded",
        "rules_deactivated",
        "auto_relations",
        "auto_causals",
        "purge_deleted",
        "backfill_linked",
    ):
        totals[k] = int(totals.get(k, 0)) + int(report.get(k, 0))
    state["last_run"] = report["at"]
    hist = state.setdefault("history", [])
    hist.insert(0, report)
    state["history"] = hist[:30]
    _save_state(state)
    return report


def status() -> dict[str, Any]:
    state = _load_state()
    pending = 0
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                """
                SELECT COUNT(*) AS n FROM consolidation_proposals
                WHERE user_id = %s AND statut = 'pending'
                """,
                (state.get("user_id") or DEFAULT_USER,),
            ).fetchone()
            if row:
                pending = int(row["n"] if isinstance(row, dict) else row[0])
        finally:
            conn.close()
    except Exception:
        pending = 0
    return {
        "ok": True,
        "active": bool(state.get("active")),
        "interval_s": int(state.get("interval_s") or INTERVAL_S),
        "user_id": state.get("user_id") or DEFAULT_USER,
        "last_run": state.get("last_run"),
        "totals": state.get("totals") or {},
        "pending_proposals": pending,
        "history": (state.get("history") or [])[:5],
    }


def start(user_id: str | None = None, interval_s: int | None = None) -> dict[str, Any]:
    state = _load_state()
    state["active"] = True
    if user_id:
        state["user_id"] = user_id
    if interval_s is not None and interval_s >= 30:
        state["interval_s"] = int(interval_s)
    _save_state(state)
    return status()


def stop() -> dict[str, Any]:
    state = _load_state()
    state["active"] = False
    _save_state(state)
    return status()


def list_proposals(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
    limit: int = 50,
) -> dict[str, Any]:
    try:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT id::text AS id, kind, fingerprint, payload, statut,
                       source, created_at
                FROM consolidation_proposals
                WHERE user_id = %s AND statut = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (user_id, statut, limit),
            ).fetchall()
        finally:
            conn.close()
        out = []
        for r in rows or []:
            d = dict(r) if not isinstance(r, dict) else dict(r)
            created = d.get("created_at")
            if hasattr(created, "isoformat"):
                d["created_at"] = created.isoformat()
            payload = d.get("payload")
            if isinstance(payload, str):
                try:
                    d["payload"] = json.loads(payload)
                except Exception:
                    pass
            out.append(d)
        return {"ok": True, "proposals": out}
    except Exception as exc:
        return {"ok": False, "proposals": [], "error": str(exc)}


def decide_proposal(
    user_id: str, proposal_id: str, *, accept: bool
) -> dict[str, Any]:
    """Accept → applique (retract / rename) ; reject → archive. Pas de DELETE forcé."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id::text AS id, kind, payload, statut
            FROM consolidation_proposals
            WHERE user_id = %s AND id = %s
            """,
            (user_id, proposal_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "proposition introuvable"}
        prop = dict(row) if not isinstance(row, dict) else row
        if prop.get("statut") != "pending":
            return {"ok": False, "error": f"déjà {prop.get('statut')}"}

        payload = prop.get("payload") or {}
        if isinstance(payload, str):
            payload = json.loads(payload)

        applied: dict[str, Any] = {}
        if accept:
            kind = prop.get("kind")
            if kind == "dedup_retract":
                ids = list(payload.get("retract_ids") or [])
                for fid in ids:
                    conn.execute(
                        """
                        UPDATE facts
                        SET valid_until = CURRENT_TIMESTAMP,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = %s AND id = %s
                          AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
                        """,
                        (user_id, fid),
                    )
                applied = {"retracted": ids}
                # Sync RAG best-effort
                try:
                    from memory.qdrant_store import delete_fact

                    for fid in ids:
                        delete_fact(fid)
                except Exception:
                    pass
            elif kind == "symbol_merge":
                from memory.relations_manage import rename_symbol

                res = rename_symbol(
                    user_id,
                    str(payload.get("ancien") or ""),
                    str(payload.get("nouveau") or ""),
                )
                applied = {"rename": res}
                if not res.get("ok"):
                    return {
                        "ok": False,
                        "error": res.get("error") or "rename échoué",
                        "data": res,
                    }
            else:
                return {"ok": False, "error": f"kind inconnu: {kind}"}

        new_statut = "accepted" if accept else "rejected"
        conn.execute(
            """
            UPDATE consolidation_proposals
            SET statut = %s
            WHERE id = %s AND user_id = %s
            """,
            (new_statut, proposal_id, user_id),
        )
        conn.commit()
        return {
            "ok": True,
            "id": proposal_id,
            "statut": new_statut,
            "applied": applied,
        }
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()
