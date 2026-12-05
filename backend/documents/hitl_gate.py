"""HITL léger pour documents structurés / recherche / mail.

Kill switches :
  HITL_STRUCTURED_DOCS=1 — create / research ne sauvent pas ; plan HITL + payload
  HITL_DOCS=1            — alias docs (mail toujours gate, H2)

Bypass : ``hitl_bypass=True`` uniquement depuis une confirmation serveur
(confirm_mail_send / acceptation de plan) — jamais depuis un payload LLM.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any


def _env_on(*names: str) -> bool:
    for name in names:
        v = os.getenv(name, "").strip().lower()
        if v in ("1", "true", "yes", "on"):
            return True
    return False


def structured_docs_hitl_enabled() -> bool:
    return _env_on("HITL_STRUCTURED_DOCS", "HITL_DOCS")


def mail_hitl_enabled() -> bool:
    """Gate outil mail — toujours actif (H2 : non désactivable)."""
    return True


def propose_pending_action(
    user_id: str,
    *,
    goal: str,
    tool: str,
    payload: dict[str, Any],
    scenario: str = "organisation",
) -> dict[str, Any]:
    """Crée un world_plan pending avec le payload d'action dans steps[0]."""
    goal = (goal or "").strip()
    if len(goal) < 3:
        return {"ok": False, "error": "objectif HITL trop court"}

    # Dédup : même goal pending
    try:
        from tools.notify import ensure_world_plan

        existing = ensure_world_plan(user_id, goal=goal[:500])
        if existing.get("deduplique"):
            return {
                "ok": True,
                "hitl_pending": True,
                "deduplique": True,
                "plan": existing,
                "reply": f"Plan HITL déjà en attente : {goal[:120]}",
            }
        # ensure_world_plan vient de créer un plan « générique » — enrichir steps
        plan_id = None
        data = existing.get("data") if isinstance(existing.get("data"), dict) else {}
        plan_id = (data or {}).get("id") or existing.get("id")
        if plan_id:
            _patch_plan_payload(
                str(plan_id),
                tool=tool,
                payload=payload,
                goal=goal,
            )
            return {
                "ok": True,
                "hitl_pending": True,
                "saved": [],
                "plan": existing,
                "plan_id": str(plan_id),
                "tool": tool,
                "reply": (
                    f"HITL docs : « {goal[:80]} » en attente de validation "
                    f"(Suivi → Plans). Aucun fichier enregistré."
                ),
            }
    except Exception:
        pass

    # Fallback insert direct
    return _insert_plan(user_id, goal=goal, tool=tool, payload=payload, scenario=scenario)


def _patch_plan_payload(
    plan_id: str,
    *,
    tool: str,
    payload: dict[str, Any],
    goal: str,
) -> None:
    from db import get_connection

    steps = [
        {
            "kind": "hitl_structured_doc" if "document" in tool or "research" in tool else "hitl_mail_send",
            "label": f"Approuver : {goal[:160]}",
            "tool": tool,
            "payload": payload,
            "status": "pending_approval",
            "at": datetime.now(timezone.utc).isoformat(),
        }
    ]
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE world_plans
            SET steps = %s::jsonb, source = 'hitl_docs:v1'
            WHERE id = %s::uuid
            """,
            (json.dumps(steps, ensure_ascii=False, default=str), plan_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def _insert_plan(
    user_id: str,
    *,
    goal: str,
    tool: str,
    payload: dict[str, Any],
    scenario: str,
) -> dict[str, Any]:
    from db import get_connection

    steps = [
        {
            "kind": "hitl_structured_doc" if "mail" not in tool else "hitl_mail_send",
            "label": f"Approuver : {goal[:160]}",
            "tool": tool,
            "payload": payload,
            "status": "pending_approval",
            "at": datetime.now(timezone.utc).isoformat(),
        }
    ]
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, steps, simulation, source)
            VALUES (%s, %s, %s, %s::jsonb, NULL, 'hitl_docs:v1')
            RETURNING id, created_at
            """,
            (
                user_id,
                goal[:500],
                scenario,
                json.dumps(steps, ensure_ascii=False, default=str),
            ),
        ).fetchone()
        conn.commit()
        plan_id = str(row["id"])
        created = row["created_at"]
        if hasattr(created, "isoformat"):
            created = created.isoformat()
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": f"HITL plan : {exc}", "hitl_pending": False}
    finally:
        conn.close()

    return {
        "ok": True,
        "hitl_pending": True,
        "saved": [],
        "plan_id": plan_id,
        "tool": tool,
        "plan": {
            "ok": True,
            "data": {
                "id": plan_id,
                "goal": goal[:500],
                "statut": "pending",
                "created_at": created,
                "steps": steps,
            },
        },
        "reply": (
            f"HITL docs : « {goal[:80]} » en attente de validation "
            f"(Suivi → Plans). Aucun fichier enregistré."
        ),
    }


def propose_mail_hitl(
    user_id: str,
    *,
    to: str,
    subject: str,
    body: str,
    attachment: str | None = None,
    invoice_number: str | None = None,
) -> dict[str, Any]:
    """Plan HITL mail — steps compatibles ``world.plan._execute_accepted_steps``.

    ``attachment`` / ``invoice_number`` : facture → accept rejoue ``send_invoice``.
    """
    from db import get_connection

    inv = (invoice_number or "").strip()
    att = (attachment or "").strip()
    goal = (
        f"[HITL mail] Envoyer {inv} à {to}"
        if inv
        else f"[HITL mail] Envoyer à {to} — {(subject or '(sans objet)')[:80]}"
    )
    action: dict[str, Any] = {
        "type": "mail_send",
        "to": to,
        "subject": subject,
        "body": body,
    }
    if att:
        action["attachment"] = att
    if inv:
        action["invoice_number"] = inv
        action["pending_send_invoice"] = True
    steps = [
        {
            "kind": "hitl_mail_send",
            "label": (
                f"Approuver envoi {inv} à {to}" if inv else f"Approuver envoi à {to}"
            ),
            "action": action,
        }
    ]
    # Dédup même goal
    try:
        from tools.notify import ensure_world_plan

        existing = ensure_world_plan(user_id, goal=goal[:500])
        if existing.get("deduplique"):
            data = existing.get("data") if isinstance(existing.get("data"), dict) else {}
            plan_id = (data or {}).get("id") or existing.get("id")
            # Re-patch steps (PJ / n° facture peuvent manquer sur un vieux plan)
            if plan_id:
                conn = get_connection()
                try:
                    conn.execute(
                        """
                        UPDATE world_plans
                        SET steps = %s::jsonb, source = 'hitl_mail:v1', scenario = 'mail'
                        WHERE id = %s::uuid
                        """,
                        (json.dumps(steps, ensure_ascii=False), str(plan_id)),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                finally:
                    conn.close()
            return {
                "ok": True,
                "hitl_pending": True,
                "deduplique": True,
                "sent": False,
                "plan_id": str(plan_id) if plan_id else None,
                "invoice_number": inv or None,
                "attachment": att or None,
                "pending_send_invoice": bool(inv),
                "to": to,
                "plan": existing,
                "reply": f"Plan HITL mail déjà en attente : {goal[:120]}",
            }
        data = existing.get("data") if isinstance(existing.get("data"), dict) else {}
        plan_id = (data or {}).get("id") or existing.get("id")
        if plan_id:
            conn = get_connection()
            try:
                conn.execute(
                    """
                    UPDATE world_plans
                    SET steps = %s::jsonb, source = 'hitl_mail:v1', scenario = 'mail'
                    WHERE id = %s::uuid
                    """,
                    (json.dumps(steps, ensure_ascii=False), str(plan_id)),
                )
                conn.commit()
            except Exception:
                conn.rollback()
            finally:
                conn.close()
            return {
                "ok": True,
                "hitl_pending": True,
                "sent": False,
                "plan_id": str(plan_id),
                "invoice_number": inv or None,
                "attachment": att or None,
                "pending_send_invoice": bool(inv),
                "to": to,
                "plan": existing,
                "reply": (
                    f"HITL mail : envoi"
                    + (f" {inv}" if inv else "")
                    + f" à {to} en attente "
                    f"(Suivi → Plans). Pas d'envoi effectué."
                ),
            }
    except Exception:
        pass

    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, steps, simulation, source)
            VALUES (%s, %s, 'mail', %s::jsonb, NULL, 'hitl_mail:v1')
            RETURNING id::text AS id
            """,
            (user_id, goal[:500], json.dumps(steps, ensure_ascii=False)),
        ).fetchone()
        conn.commit()
        plan_id = str(row["id"] if isinstance(row, dict) else row[0])
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": f"HITL mail plan : {exc}", "sent": False}
    finally:
        conn.close()

    return {
        "ok": True,
        "hitl_pending": True,
        "sent": False,
        "plan_id": plan_id,
        "invoice_number": inv or None,
        "attachment": att or None,
        "pending_send_invoice": bool(inv),
        "to": to,
        "reply": (
            f"HITL mail : envoi"
            + (f" {inv}" if inv else "")
            + f" à {to} en attente "
            f"(Suivi → Plans). Pas d'envoi effectué."
        ),
    }
