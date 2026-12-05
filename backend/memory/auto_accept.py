"""Phase 13 — HITL progressif : auto-accept des candidates redondantes.

Règles (déterministes, kill switch env) :
- support ≥ HITL_AUTO_MIN_SUPPORT
- confiance de la source ≥ HITL_AUTO_MIN_SOURCE
- aucune candidate de même signature jamais rejetée
- HITL_AUTO_ACCEPT ≠ 0

Les acceptations auto sont marquées `auto_accepted=True` pour revue a posteriori.
"""

from __future__ import annotations

import os
import re
from typing import Any

from db import get_connection
from memory.conflicts import confiance_de_source

ACTIVE = os.getenv("HITL_AUTO_ACCEPT", "1") not in ("", "0", "false", "False")
MIN_SUPPORT = int(os.getenv("HITL_AUTO_MIN_SUPPORT", "3"))
MIN_SOURCE = float(os.getenv("HITL_AUTO_MIN_SOURCE", "0.85"))
CAUSAL_MIN_OCC = int(os.getenv("HITL_AUTO_CAUSAL_MIN_OCC", "5"))
CAUSAL_MIN_TAUX = float(os.getenv("HITL_AUTO_CAUSAL_MIN_TAUX", "0.85"))
# Transitions delta_slots : barre dédiée (ne baisse pas celle des anomalies)
CAUSAL_TRANSITION_MIN_OCC = int(os.getenv("HITL_AUTO_CAUSAL_TRANSITION_MIN_OCC", "4"))
CAUSAL_TRANSITION_MIN_TAUX = float(os.getenv("HITL_AUTO_CAUSAL_TRANSITION_MIN_TAUX", "0.80"))

_GENERALIZE_RE = re.compile(r"^consolidation:generalize:(\d+)$")

# Ne jamais auto-promouvoir le bruit AST exploration → graphe
AST_PAIR_RELS = frozenset({"definit_fonction", "definit_methode", "importe"})


def is_system_rel_blocked(rel: str | None) -> bool:
    """Relations système (route_vers, execute_via, déclencheurs…) : jamais d'auto-accept."""
    from core.system_relations import is_system_relation

    return is_system_relation(rel)


def is_veille_blocked(source: str | None, tags: list | None = None) -> bool:
    """Candidates veille marché : jamais d'auto-accept (HITL obligatoire)."""
    s = (source or "").casefold()
    if "veille" in s or s.startswith("web:veille:"):
        return True
    tagset = {str(t).casefold() for t in (tags or []) if t}
    return "veille" in tagset or "veille-marche" in tagset


def status() -> dict[str, Any]:
    return {
        "ok": True,
        "active": ACTIVE,
        "min_support": MIN_SUPPORT,
        "min_source": MIN_SOURCE,
        "causal_min_occ": CAUSAL_MIN_OCC,
        "causal_min_taux": CAUSAL_MIN_TAUX,
        "causal_transition_min_occ": CAUSAL_TRANSITION_MIN_OCC,
        "causal_transition_min_taux": CAUSAL_TRANSITION_MIN_TAUX,
        "blocked_ast_rels": sorted(AST_PAIR_RELS),
        "blocked_system_rels": True,
        "veille_auto_blocked": True,
    }


def support_from_source(source: str | None, fallback: int = 1) -> int:
    """Extrait le support embarqué (ex. consolidation:generalize:5)."""
    m = _GENERALIZE_RE.match((source or "").strip())
    if m:
        return max(fallback, int(m.group(1)))
    return max(1, fallback)


def _never_rejected_relation(
    conn, user_id: str, kind: str, gauche: str, rel: str, droite: str
) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM relation_candidates
        WHERE user_id = %s AND kind = %s AND gauche = %s AND rel = %s
          AND droite = %s AND statut = 'rejected'
        LIMIT 1
        """,
        (user_id, kind, gauche, rel, droite),
    ).fetchone()
    return row is None


def _never_rejected_causal(conn, user_id: str, metrique_a: str, metrique_b: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM causal_candidates
        WHERE user_id = %s AND metrique_a = %s AND metrique_b = %s
          AND statut = 'rejected'
        LIMIT 1
        """,
        (user_id, metrique_a, metrique_b),
    ).fetchone()
    return row is None


def eligible_relation(cand: dict, *, source_confiance: float | None = None) -> bool:
    """Test pur (sans I/O) — utile aux tests unitaires."""
    if not ACTIVE:
        return False
    if is_veille_blocked(cand.get("source"), cand.get("tags")):
        return False
    rel = (cand.get("rel") or "").strip().casefold()
    if rel in AST_PAIR_RELS:
        return False
    if is_system_rel_blocked(cand.get("rel") or rel):
        return False
    support = int(cand.get("support") or 1)
    support = max(support, support_from_source(cand.get("source"), support))
    if support < MIN_SUPPORT:
        return False
    conf = (
        float(source_confiance)
        if source_confiance is not None
        else 1.0
    )
    if conf < MIN_SOURCE:
        return False
    if cand.get("ever_rejected"):
        return False
    return True


def eligible_causal(cand: dict) -> bool:
    if not ACTIVE:
        return False
    source = str(cand.get("source") or "")
    if source.startswith("learn:delta_slots"):
        min_occ, min_taux = CAUSAL_TRANSITION_MIN_OCC, CAUSAL_TRANSITION_MIN_TAUX
    else:
        min_occ, min_taux = CAUSAL_MIN_OCC, CAUSAL_MIN_TAUX
    if int(cand.get("occurrences") or 0) < min_occ:
        return False
    if float(cand.get("taux") or 0) < min_taux:
        return False
    if cand.get("ever_rejected"):
        return False
    return True


def try_auto_accept_relation(user_id: str, candidate_id: str) -> dict[str, Any]:
    """Accepte une candidate relation si eligible. No-op sinon."""
    if not ACTIVE:
        return {"ok": True, "accepted": False, "reason": "kill_switch"}

    conn = get_connection()
    try:
        cand = conn.execute(
            """
            SELECT id, user_id, kind, gauche, rel, droite, statut, source, support,
                   fact_id
            FROM relation_candidates
            WHERE user_id = %s AND id = %s
            """,
            (user_id, candidate_id),
        ).fetchone()
        if not cand or cand["statut"] != "pending":
            return {"ok": True, "accepted": False, "reason": "not_pending"}
        if is_veille_blocked(cand.get("source")):
            return {"ok": True, "accepted": False, "reason": "veille_hitl"}
        # Tags du fait source (si présents) — second filet veille
        fact_tags: list = []
        try:
            fid = cand.get("fact_id")
            if fid:
                frow = conn.execute(
                    "SELECT tags FROM facts WHERE id = %s",
                    (fid,),
                ).fetchone()
                if frow:
                    fact_tags = list(
                        frow["tags"] if isinstance(frow, dict) else (frow[0] or [])
                    )
        except Exception:
            fact_tags = []
        if is_veille_blocked(cand.get("source"), fact_tags):
            return {"ok": True, "accepted": False, "reason": "veille_hitl"}
        if not _never_rejected_relation(
            conn,
            user_id,
            cand["kind"],
            cand["gauche"],
            cand["rel"],
            cand["droite"],
        ):
            return {"ok": True, "accepted": False, "reason": "ever_rejected"}
        conf = confiance_de_source(conn, cand.get("source") or "user")
        probe = {
            "support": cand.get("support") or 1,
            "source": cand.get("source"),
            "rel": cand.get("rel") or "",
            "kind": cand.get("kind") or "",
            "tags": fact_tags,
        }
        if (probe["rel"] or "").strip().casefold() in AST_PAIR_RELS:
            return {"ok": True, "accepted": False, "reason": "ast_noise"}
        if is_system_rel_blocked(probe.get("rel")):
            return {"ok": True, "accepted": False, "reason": "system_relation"}
        if not eligible_relation(probe, source_confiance=conf):
            if is_veille_blocked(probe.get("source"), fact_tags):
                reason = "veille_hitl"
            elif is_system_rel_blocked(probe.get("rel")):
                reason = "system_relation"
            else:
                reason = "thresholds"
            return {
                "ok": True,
                "accepted": False,
                "reason": reason,
                "support": int(probe["support"]),
                "source_confiance": conf,
            }
    finally:
        conn.close()

    from memory.relations_candidates import decide_candidate

    res = decide_candidate(user_id, candidate_id, accept=True)
    if not res.get("ok"):
        return {**res, "accepted": False}
    # Marquer auto
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE relation_candidates
            SET auto_accepted = TRUE
            WHERE id = %s AND statut = 'accepted'
            """,
            (candidate_id,),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e), "accepted": False}
    finally:
        conn.close()
    return {
        "ok": True,
        "accepted": True,
        "id": candidate_id,
        "kind": "relation",
        "data": res.get("data"),
    }


def try_auto_accept_causal(user_id: str, candidate_id: str) -> dict[str, Any]:
    if not ACTIVE:
        return {"ok": True, "accepted": False, "reason": "kill_switch"}

    conn = get_connection()
    try:
        cand = conn.execute(
            """
            SELECT id, user_id, metrique_a, metrique_b, occurrences, taux, statut, source
            FROM causal_candidates
            WHERE user_id = %s AND id = %s
            """,
            (user_id, candidate_id),
        ).fetchone()
        if not cand or cand["statut"] != "pending":
            return {"ok": True, "accepted": False, "reason": "not_pending"}
        if not _never_rejected_causal(
            conn, user_id, cand["metrique_a"], cand["metrique_b"]
        ):
            return {"ok": True, "accepted": False, "reason": "ever_rejected"}
        if not eligible_causal(dict(cand)):
            return {"ok": True, "accepted": False, "reason": "thresholds"}
    finally:
        conn.close()

    from causality.learn import decide_candidate

    res = decide_candidate(user_id, candidate_id, accept=True)
    if not res.get("ok"):
        return {**res, "accepted": False}
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE causal_candidates
            SET auto_accepted = TRUE
            WHERE id = %s AND statut = 'accepted'
            """,
            (candidate_id,),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e), "accepted": False}
    finally:
        conn.close()
    return {
        "ok": True,
        "accepted": True,
        "id": candidate_id,
        "kind": "causal",
        "data": res.get("data"),
    }


def sweep(user_id: str, *, limit: int = 50) -> dict[str, Any]:
    """Parcourt les pending et auto-accepte celles éligibles."""
    if not ACTIVE:
        return {"ok": True, "active": False, "relations": [], "causals": []}

    limit = max(1, min(int(limit), 200))
    relations: list[dict] = []
    causals: list[dict] = []

    conn = get_connection()
    try:
        rel_ids = [
            str(r["id"])
            for r in conn.execute(
                """
                SELECT id FROM relation_candidates
                WHERE user_id = %s AND statut = 'pending'
                ORDER BY support DESC, created_at ASC
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
            or []
        ]
        cau_ids = [
            str(r["id"])
            for r in conn.execute(
                """
                SELECT id FROM causal_candidates
                WHERE user_id = %s AND statut = 'pending'
                ORDER BY taux DESC, occurrences DESC, created_at ASC
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
            or []
        ]
    finally:
        conn.close()

    for cid in rel_ids:
        out = try_auto_accept_relation(user_id, cid)
        if out.get("accepted"):
            relations.append(out)
    for cid in cau_ids:
        out = try_auto_accept_causal(user_id, cid)
        if out.get("accepted"):
            causals.append(out)

    return {
        "ok": True,
        "active": True,
        "relations": relations,
        "causals": causals,
        "relations_count": len(relations),
        "causals_count": len(causals),
    }


def list_auto_accepted(
    user_id: str, *, kind: str = "relation", limit: int = 50
) -> dict[str, Any]:
    """Revue a posteriori des acceptations automatiques."""
    limit = max(1, min(int(limit), 200))
    conn = get_connection()
    try:
        if kind == "causal":
            rows = conn.execute(
                """
                SELECT id, metrique_a, metrique_b, occurrences, taux, source,
                       decided_at, created_at
                FROM causal_candidates
                WHERE user_id = %s AND auto_accepted = TRUE AND statut = 'accepted'
                ORDER BY decided_at DESC NULLS LAST
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, kind, gauche, rel, droite, support, source,
                       decided_at, created_at
                FROM relation_candidates
                WHERE user_id = %s AND auto_accepted = TRUE AND statut = 'accepted'
                ORDER BY decided_at DESC NULLS LAST
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            r["id"] = str(r["id"])
            for k in ("created_at", "decided_at"):
                if r.get(k) is not None and hasattr(r[k], "isoformat"):
                    r[k] = r[k].isoformat()
            data.append(r)
        return {"ok": True, "kind": kind, "data": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
