"""Événements (Phase 8) — observations ponctuelles datées, table séparée.

Un événement = quelque chose qui s'est passé à un instant T (anomalie de
capteur, événement déclenché par une règle causale). Contrairement à un
fait (assertion universelle à validité), il n'est ni rétracté ni filtré :
c'est un journal horodaté. Le cloisonnement recall personnel / sindia-system
est inchangé — les événements capteur restent hors de la mémoire de l'utilisateur.
"""

from __future__ import annotations

from db import get_connection


def create_event(
    contenu: str,
    user_id: str,
    source: str,
    tags: list[str] | None = None,
    metrique: str | None = None,
    valeur: float | None = None,
    unite: str | None = None,
    seuil: float | None = None,
    rule_id: str | None = None,
    conn=None,
) -> dict:
    """Écrit un événement. `conn` optionnel : réutilise la connexion de
    l'appelant (transaction partagée), sinon ouvre la sienne. Best-effort :
    jamais d'exception vers l'appelant (hook perceptif/causal)."""
    if not (contenu or "").strip():
        return {"ok": False, "error": "contenu requis"}
    propre = False
    if conn is None:
        conn = get_connection()
        propre = True
    try:
        row = conn.execute(
            """
            INSERT INTO events (user_id, contenu, source, metrique, valeur,
                                unite, seuil, rule_id, tags)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, created_at
            """,
            (
                user_id, contenu.strip(), source or "inconnu",
                metrique, valeur, unite, seuil,
                rule_id, list(tags or []),
            ),
        ).fetchone()
        if propre:
            conn.commit()
        return {"ok": True, "data": {"id": str(row["id"]),
                                     "created_at": row["created_at"].isoformat()}}
    except Exception as e:
        if propre:
            try:
                conn.rollback()
            except Exception:
                pass
        return {"ok": False, "error": str(e)}
    finally:
        if propre:
            try:
                conn.close()
            except Exception:
                pass


def journal_events(user_id: str, limit: int = 50) -> dict:
    """Derniers événements d'un user (chronologiques, filtrables)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, contenu, source, metrique, valeur, unite,
                   seuil, rule_id, tags, created_at
            FROM events WHERE user_id = %s
            ORDER BY created_at DESC LIMIT %s
            """,
            (user_id, max(1, int(limit))),
        ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            r["id"] = str(r["id"])
            r["rule_id"] = str(r["rule_id"]) if r.get("rule_id") else None
            if r.get("created_at") is not None and hasattr(r["created_at"], "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
            data.append(r)
        return {"ok": True, "data": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
