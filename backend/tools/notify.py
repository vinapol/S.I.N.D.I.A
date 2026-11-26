"""Toast bureau — outil safe pour règles causales manuelles."""

from __future__ import annotations


def desktop_notify(
    user_id: str = "",
    title: str = "S.I.N.D.I.A.",
    body: str = "",
    **_extra,
) -> dict:
    """Notification bureau (notify-send / toast). Lecture seule côté système."""
    del user_id, _extra  # signature tools uniforme (+ manual_key des règles)
    try:
        from perception.desktop_toast import show_desktop_alert

        show_desktop_alert(
            title=str(title or "S.I.N.D.I.A."),
            body=str(body or ""),
            channel="causal",
        )
        return {"ok": True, "title": title, "body": (body or "")[:200]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def ensure_world_plan(user_id: str, goal: str = "", **_extra) -> dict:
    """Crée un plan HITL si aucun pending n'existe déjà pour le même objectif."""
    del _extra
    from db import get_connection
    from world.plan import propose_plan

    goal = (goal or "").strip()
    if len(goal) < 3:
        return {"ok": False, "error": "objectif trop court"}

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id::text AS id FROM world_plans
            WHERE user_id = %s AND statut = 'pending'
              AND lower(goal) = lower(%s)
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id, goal),
        ).fetchone()
    finally:
        conn.close()

    if row:
        return {
            "ok": True,
            "deduplique": True,
            "data": {"id": row["id"] if isinstance(row, dict) else row[0]},
        }
    return propose_plan(user_id, goal)
