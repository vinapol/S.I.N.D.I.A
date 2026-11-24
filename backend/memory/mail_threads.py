"""Fils mail suivis + relances datées (horloge propre)."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from typing import Any

from core.horloge import maintenant
from db import get_connection

# Délai avant 1ʳᵉ proposition de relance (jours)
RELANCE_DAYS = int(os.getenv("MAIL_RELANCE_DAYS", "3"))


def record_sent(
    user_id: str,
    *,
    to: str,
    subject: str,
    body: str = "",
    gmail_id: str | None = None,
    thread_id: str | None = None,
    relance_days: int | None = None,
) -> dict[str, Any]:
    """Enregistre un envoi et planifie la 1ʳᵉ relance via maintenant()."""
    now = maintenant()
    days = RELANCE_DAYS if relance_days is None else max(1, int(relance_days))
    due = now + timedelta(days=days)
    snippet = (body or "").strip().replace("\n", " ")[:240]
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO mail_threads (
                user_id, gmail_id, thread_id, to_addr, subject, snippet,
                sent_at, due_relance_at, statut
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'waiting')
            RETURNING id, sent_at, due_relance_at, statut
            """,
            (
                user_id,
                gmail_id,
                thread_id,
                to,
                subject or "(sans objet)",
                snippet,
                now,
                due,
            ),
        ).fetchone()
        conn.commit()
        return {
            "ok": True,
            "id": str(row["id"]),
            "sent_at": row["sent_at"].isoformat()
            if hasattr(row["sent_at"], "isoformat")
            else str(row["sent_at"]),
            "due_relance_at": row["due_relance_at"].isoformat()
            if hasattr(row["due_relance_at"], "isoformat")
            else str(row["due_relance_at"]),
            "statut": row["statut"],
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_threads(
    user_id: str,
    *,
    statut: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        if statut:
            rows = conn.execute(
                """
                SELECT * FROM mail_threads
                WHERE user_id = %s AND statut = %s
                ORDER BY sent_at DESC
                LIMIT %s
                """,
                (user_id, statut, max(1, min(limit, 100))),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM mail_threads
                WHERE user_id = %s AND statut <> 'closed'
                ORDER BY sent_at DESC
                LIMIT %s
                """,
                (user_id, max(1, min(limit, 100))),
            ).fetchall()
        return {"ok": True, "data": [_row(r) for r in rows], "count": len(rows)}
    except Exception as e:
        return {"ok": False, "error": str(e), "data": [], "count": 0}
    finally:
        conn.close()


def due_relances(user_id: str, limit: int = 20) -> dict[str, Any]:
    """Fils dont due_relance_at <= maintenant() (proposition de relance)."""
    now = maintenant()
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT * FROM mail_threads
            WHERE user_id = %s
              AND statut IN ('waiting', 'open', 'snoozed')
              AND due_relance_at IS NOT NULL
              AND due_relance_at <= %s
            ORDER BY due_relance_at ASC
            LIMIT %s
            """,
            (user_id, now, max(1, min(limit, 50))),
        ).fetchall()
        return {
            "ok": True,
            "now": now.isoformat(),
            "data": [_row(r) for r in rows],
            "count": len(rows),
        }
    except Exception as e:
        return {"ok": False, "error": str(e), "data": [], "count": 0, "now": now.isoformat()}
    finally:
        conn.close()


def snooze(user_id: str, thread_id: str, days: int = 2) -> dict[str, Any]:
    now = maintenant()
    due = now + timedelta(days=max(1, int(days)))
    conn = get_connection()
    try:
        row = conn.execute(
            """
            UPDATE mail_threads
            SET due_relance_at = %s, statut = 'snoozed', updated_at = %s
            WHERE id = %s::uuid AND user_id = %s
            RETURNING id, due_relance_at, statut
            """,
            (due, now, thread_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "fil introuvable"}
        return {
            "ok": True,
            "id": str(row["id"]),
            "due_relance_at": row["due_relance_at"].isoformat()
            if hasattr(row["due_relance_at"], "isoformat")
            else str(row["due_relance_at"]),
            "statut": row["statut"],
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def mark_relanced(user_id: str, thread_id: str, *, next_days: int = 7) -> dict[str, Any]:
    """Après une relance envoyée : compteur + prochaine échéance."""
    now = maintenant()
    due = now + timedelta(days=max(1, int(next_days)))
    conn = get_connection()
    try:
        row = conn.execute(
            """
            UPDATE mail_threads
            SET last_relance_at = %s,
                relance_count = relance_count + 1,
                due_relance_at = %s,
                statut = 'waiting',
                updated_at = %s
            WHERE id = %s::uuid AND user_id = %s
            RETURNING id, relance_count, due_relance_at
            """,
            (now, due, now, thread_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "fil introuvable"}
        return {
            "ok": True,
            "id": str(row["id"]),
            "relance_count": row["relance_count"],
            "due_relance_at": row["due_relance_at"].isoformat()
            if hasattr(row["due_relance_at"], "isoformat")
            else str(row["due_relance_at"]),
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def close_thread(user_id: str, thread_id: str) -> dict[str, Any]:
    now = maintenant()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            UPDATE mail_threads
            SET statut = 'closed', updated_at = %s
            WHERE id = %s::uuid AND user_id = %s
            RETURNING id
            """,
            (now, thread_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "fil introuvable"}
        return {"ok": True, "id": str(row["id"])}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def mark_replied(
    user_id: str,
    thread_id: str,
    *,
    reply: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Passe le fil en replied — coupe la relance automatique."""
    now = maintenant()
    meta_patch = {
        "reply_from": (reply or {}).get("from"),
        "reply_date": (reply or {}).get("date"),
        "reply_snippet": (reply or {}).get("snippet"),
        "reply_id": (reply or {}).get("id"),
        "replied_at": now.isoformat(),
    }
    conn = get_connection()
    try:
        row = conn.execute(
            """
            UPDATE mail_threads
            SET statut = 'replied',
                due_relance_at = NULL,
                meta = COALESCE(meta, '{}'::jsonb) || %s::jsonb,
                updated_at = %s
            WHERE id = %s::uuid AND user_id = %s
              AND statut <> 'closed'
            RETURNING id, statut, meta
            """,
            (json.dumps(meta_patch, ensure_ascii=False), now, thread_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "fil introuvable"}
        return {
            "ok": True,
            "id": str(row["id"]),
            "statut": row["statut"],
            "meta": row["meta"] if isinstance(row["meta"], dict) else meta_patch,
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def sync_replies(user_id: str, limit: int = 40) -> dict[str, Any]:
    """Interroge Gmail pour chaque fil ouvert et marque les réponses.

    Utilise thread_id + gmail_id ; sans thread_id le fil est ignoré.
    """
    from tools.google_api import mail_detect_reply, mail_profile_email

    listed = list_threads(user_id, limit=limit)
    if not listed.get("ok"):
        return listed
    open_rows = [
        r
        for r in (listed.get("data") or [])
        if r.get("statut") in {"waiting", "open", "snoozed"} and r.get("thread_id")
    ]
    profile = mail_profile_email()
    our_email = profile.get("email") if profile.get("ok") else None

    marked: list[dict[str, Any]] = []
    checked = 0
    errors: list[str] = []
    for row in open_rows:
        checked += 1
        det = mail_detect_reply(
            str(row["thread_id"]),
            our_message_id=row.get("gmail_id"),
            our_email=our_email,
        )
        if not det.get("ok"):
            errors.append(str(det.get("error") or "erreur fil"))
            continue
        if not det.get("replied"):
            continue
        upd = mark_replied(user_id, str(row["id"]), reply=det.get("reply") or {})
        if upd.get("ok"):
            marked.append(
                {
                    "id": str(row["id"]),
                    "subject": row.get("subject"),
                    "to": row.get("to_addr") or row.get("to"),
                    "reply_from": (det.get("reply") or {}).get("from"),
                }
            )

    return {
        "ok": True,
        "checked": checked,
        "replied": len(marked),
        "data": marked,
        "errors": errors[:5],
        "our_email": our_email,
        "now": maintenant().isoformat(),
    }


def format_due_reply(result: dict[str, Any]) -> str:
    """Narration courte pour le chat (les dates restent parlables via TTS)."""
    rows = result.get("data") or []
    if not rows:
        return "Aucune relance due pour l'instant."
    parts = []
    for r in rows[:5]:
        due = str(r.get("due_relance_at") or "")[:16].replace("T", " ")
        subj = r.get("subject") or "(sans objet)"
        parts.append(f"{subj} → {r.get('to')} (échéance {due})")
    n = int(result.get("count") or len(rows))
    more = f" et {n - 5} autres" if n > 5 else ""
    return f"{n} relance{'s' if n > 1 else ''} à proposer : " + "; ".join(parts) + more + "."


def _row(r: Any) -> dict[str, Any]:
    out = dict(r)
    for k, v in list(out.items()):
        if hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, (bytes, memoryview)):
            out[k] = str(v)
        elif k == "meta" and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except Exception:
                pass
    if "id" in out:
        out["id"] = str(out["id"])
    return out
