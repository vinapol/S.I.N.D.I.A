"""Auto-alimentation du graphe de relations — file de validation (Phase 2+).

Les faits écrits en mémoire (Phase 1) sont découpés en relations candidates
déterministes (subset / instance / pair, réutilisation de la signature de
Phase 2). Rien n'entre dans le graphe sans validation humaine :
pending → accept (écrit dans relation_*) ou reject.
"""

from __future__ import annotations

import re

from core.relations_ops import add_pair
from core.relations_store import add_instance, add_subset
from db import get_connection
from input.parse_guard import spatial_pair
from memory.conflicts import signature

# « les X sont des Y » → subset ; « le/un X est un Y » → instance
_PLURIEL_RE = re.compile(r"(?i)^les\s+")
# Localisation spatiale et négations : spatial_pair du parse_guard — partagé
# avec le fast_path et correct_intent, pas de divergence possible. « à » seul
# est écarté : ambigu (« ce livre est à moi », « à 500 km »).


def extract_candidates(content: str) -> list[dict]:
    """Relations candidates d'un fait : [{kind, gauche, rel, droite}].

    Déterministe : réutilise la signature (sujet, verbe, objet, polarité).
    Seules les assertions positives produisent des candidats.
    """
    text = (content or "").strip()
    if text.rstrip().endswith("?"):
        # Une question n'écrit pas une croyance : jamais de candidate.
        return []
    # Localisation spatiale d'abord : sans elle, « lyon est en france »
    # produisait une fausse candidate instance (droite = « en france »).
    spat = spatial_pair(text)
    if spat:
        return [
            {
                "kind": "pair",
                "gauche": spat[0],
                "rel": "situé_dans",
                "droite": spat[1],
            }
        ]
    sig = signature(text)
    if sig is None or not sig["polarite"]:
        return []
    est_pluriel = bool(_PLURIEL_RE.match(text))
    if sig["verbe"] == "est":
        kind = "subset" if est_pluriel else "instance"
        return [{"kind": kind, "gauche": sig["sujet"], "rel": "", "droite": sig["objet"]}]
    return [
        {
            "kind": "pair",
            "gauche": sig["sujet"],
            "rel": sig["verbe"],
            "droite": sig["objet"],
        }
    ]


def propose_candidates(
    conn, user_id: str, fact_id: str, content: str, source: str = "user"
) -> list[dict]:
    """Insère les candidates d'un fait (best-effort, droits sur la même conn).

    Pending déjà présent → incrément de `support` (Phase 13, redondance).
    """
    from memory.auto_accept import support_from_source

    out: list[dict] = []
    for cand in extract_candidates(content):
        # Anti-AST seulement — le whitelist métier reste dans graph_feed
        # (mail/code/plan). Ici on protège la Phase 2bis (faits → candidates).
        try:
            from world.graph_feed import is_ast_noise_candidate

            if is_ast_noise_candidate(
                cand.get("kind") or "",
                cand.get("gauche") or "",
                cand.get("rel") or "",
                cand.get("droite") or "",
            ):
                continue
        except Exception:
            pass
        try:
            initial_support = support_from_source(source, 1)
            row = conn.execute(
                """
                INSERT INTO relation_candidates
                    (user_id, kind, gauche, rel, droite, fact_id, source, support)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, kind, gauche, rel, droite, statut)
                DO UPDATE SET
                    support = GREATEST(
                        relation_candidates.support + 1,
                        EXCLUDED.support
                    ),
                    fact_id = COALESCE(EXCLUDED.fact_id, relation_candidates.fact_id)
                WHERE relation_candidates.statut = 'pending'
                RETURNING id, support
                """,
                (
                    user_id,
                    cand["kind"],
                    cand["gauche"],
                    cand["rel"],
                    cand["droite"],
                    fact_id,
                    source,
                    initial_support,
                ),
            ).fetchone()
            if row:
                out.append(
                    {
                        **cand,
                        "id": str(row["id"]),
                        "support": int(row.get("support") or initial_support),
                    }
                )
        except Exception:
            continue
    return out


def list_candidates(
    user_id: str,
    statut: str = "pending",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    if statut not in ("pending", "accepted", "rejected"):
        return {"ok": False, "error": "statut invalide"}
    try:
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        return {"ok": False, "error": "limit/offset invalides"}

    conn = get_connection()
    try:
        count_row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM relation_candidates
            WHERE user_id = %s AND statut = %s
            """,
            (user_id, statut),
        ).fetchone()
        if count_row is None:
            total = 0
        elif isinstance(count_row, dict) and "n" in count_row:
            total = int(count_row["n"])
        elif isinstance(count_row, (list, tuple)):
            total = int(count_row[0])
        else:
            # FakeConn / drivers atypiques : total recalculé après lecture
            total = -1

        rows = conn.execute(
            """
            SELECT id, user_id, kind, gauche, rel, droite, statut,
                   fact_id, source, support, auto_accepted,
                   created_at, decided_at
            FROM relation_candidates WHERE user_id = %s AND statut = %s
            ORDER BY created_at DESC LIMIT %s OFFSET %s
            """,
            (user_id, statut, limit, offset),
        ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            r["id"] = str(r["id"])
            r["fact_id"] = str(r["fact_id"]) if r.get("fact_id") else None
            r["support"] = int(r.get("support") or 1)
            r["auto_accepted"] = bool(r.get("auto_accepted"))
            for key in ("created_at", "decided_at"):
                if r.get(key) is not None and hasattr(r[key], "isoformat"):
                    r[key] = r[key].isoformat()
            data.append(r)
        if total < 0:
            total = offset + len(data)
        return {
            "ok": True,
            "data": data,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def decide_candidate(user_id: str, candidate_id: str, accept: bool) -> dict:
    """Grève : accept → écrit la relation dans le graphe ; reject → archive."""
    conn = get_connection()
    try:
        cand = conn.execute(
            """
            SELECT id, user_id, kind, gauche, rel, droite, statut
            FROM relation_candidates
            WHERE user_id = %s AND id = %s
            """,
            (user_id, candidate_id),
        ).fetchone()
        if not cand:
            return {"ok": False, "error": "candidate introuvable"}
        if cand["statut"] != "pending":
            return {"ok": False, "error": f"déjà tranchée ({cand['statut']})"}
        conn.execute(
            """
            UPDATE relation_candidates
            SET statut = %s, decided_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            ("accepted" if accept else "rejected", candidate_id),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    if not accept:
        return {"ok": True, "data": {"id": candidate_id, "statut": "rejected"}}

    # Écriture dans le graphe via le store existant (sa propre connexion)
    if cand["kind"] == "subset":
        res = add_subset(user_id, cand["gauche"], cand["droite"])
    elif cand["kind"] == "instance":
        res = add_instance(user_id, cand["gauche"], cand["droite"])
    else:
        res = add_pair(user_id, cand["rel"], cand["gauche"], cand["droite"])
    if not res.get("ok"):
        # La candidate reste collée : pas de relation écrite
        conn2 = get_connection()
        try:
            conn2.execute(
                "UPDATE relation_candidates SET statut = 'pending', decided_at = NULL WHERE id = %s",
                (candidate_id,),
            )
            conn2.commit()
        except Exception:
            pass
        finally:
            conn2.close()
        return {**res, "candidate_id": candidate_id}
    return {"ok": True, "data": {"id": candidate_id, "statut": "accepted", "relation": res}}
