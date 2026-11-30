"""Phase 5 puissance — règles causales manuelles (pas de CAUSAL_LEARN).

Catalogue déterministe + seed idempotent. Actions : toast bureau, plan HITL,
rappel agenda.
"""

from __future__ import annotations

import json
import os
from typing import Any

from causality.engine import upsert_regle
from db import get_connection
from core.identity import DEFAULT_USER_ID

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

# Clés stables — re-seed = no-op si déjà présentes
MANUAL_RULES: list[dict[str, Any]] = [
    {
        "key": "ram_toast",
        "metrique": "ram_pct",
        "op": ">",
        "seuil": 85.0,
        "periodes": 1,
        "action_kind": "tool",
        "tool_name": "desktop_notify",
        "args_json": {
            "title": "RAM haute",
            "body": "Mémoire au-dessus de 85 % — libère des apps ou du cache.",
        },
        "anti_spam_s": 600,
        "confiance": 0.9,
    },
    {
        "key": "disk_toast",
        "metrique": "disk_pct",
        "op": ">",
        "seuil": 90.0,
        "periodes": 1,
        "action_kind": "tool",
        "tool_name": "desktop_notify",
        "args_json": {
            "title": "Disque plein",
            "body": "Espace disque > 90 % — ménage recommandé.",
        },
        "anti_spam_s": 1800,
        "confiance": 0.9,
    },
    {
        "key": "mail_utile_plan",
        "metrique": "mail_utile_pending",
        "op": ">",
        "seuil": 0.0,
        "periodes": 1,
        "action_kind": "tool",
        "tool_name": "ensure_world_plan",
        "args_json": {
            "goal": "Traiter les mails utiles en attente (triage HITL)",
        },
        "anti_spam_s": 3600,
        "confiance": 0.85,
    },
    {
        "key": "agenda_rappel",
        "metrique": "agenda_soon_h",
        "op": ">",
        "seuil": 0.0,
        "periodes": 1,
        "action_kind": "tool",
        "tool_name": "desktop_notify",
        "args_json": {
            "title": "Rappel agenda",
            "body": "Événement dans moins de 2 h — consulte ton agenda.",
        },
        "anti_spam_s": 1800,
        "confiance": 0.85,
    },
    {
        "key": "agenda_jour_event",
        "metrique": "agenda_events_today",
        "op": ">",
        "seuil": 0.0,
        "periodes": 1,
        "action_kind": "evenement",
        "evenement": "[manual:agenda_jour_event] Agenda du jour : événements prévus",
        "anti_spam_s": 21600,
        "confiance": 0.8,
    },
    {
        "key": "daily_pack",
        "metrique": "heure_bureau",
        "op": ">",
        "seuil": 0.0,
        "periodes": 1,
        "action_kind": "tool",
        "tool_name": "ensure_daily_objectives",
        "args_json": {},
        "anti_spam_s": 72000,
        "confiance": 0.9,
    },
]


def _fingerprint(rule: dict[str, Any]) -> str:
    return str(rule.get("key") or "")


def _args_with_key(rule: dict[str, Any]) -> dict:
    args = dict(rule.get("args_json") or {})
    args["manual_key"] = _fingerprint(rule)
    return args


def _find_existing(conn, user_id: str, rule: dict[str, Any]) -> str | None:
    key = _fingerprint(rule)
    kind = rule["action_kind"]
    if kind == "tool":
        rows = conn.execute(
            """
            SELECT id::text AS id, args_json FROM causal_rules
            WHERE user_id = %s AND active
              AND metrique = %s AND action_kind = 'tool' AND tool_name = %s
            """,
            (user_id, rule["metrique"], rule.get("tool_name")),
        ).fetchall()
        for r in rows or []:
            args = r["args_json"] if isinstance(r, dict) else r[1]
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except Exception:
                    args = {}
            if (args or {}).get("manual_key") == key:
                return str(r["id"] if isinstance(r, dict) else r[0])
        return None
    # evenement — marqueur [manual:<key>] ; fallback métrique (évite re-seed spam)
    marker = f"[manual:{key}]"
    row = conn.execute(
        """
        SELECT id::text AS id FROM causal_rules
        WHERE user_id = %s AND active AND action_kind = 'evenement'
          AND (
            evenement LIKE %s
            OR (metrique = %s AND evenement LIKE '[manual:%%')
          )
        ORDER BY created_at ASC
        LIMIT 1
        """,
        (user_id, f"{marker}%", rule["metrique"]),
    ).fetchone()
    if not row:
        return None
    return str(row["id"] if isinstance(row, dict) else row[0])


def _ensure_perception_jobs(user_id: str) -> dict[str, Any]:
    """Aligne jobs machine / sindia / agenda sur les métriques des règles."""
    try:
        from perception.engine import upsert_job

        jobs = [
            upsert_job(
                user_id=user_id,
                capteur="machine",
                intervalle_s=60,
                seuils={
                    "ram_pct": 85.0,
                    "disk_pct": 90.0,
                    "cpu_pct": 95.0,
                    "swap_pct": 90.0,
                },
                active=True,
            ),
            upsert_job(
                user_id=user_id,
                capteur="sindia",
                intervalle_s=180,
                seuils={
                    "mail_utile_pending": 0.0,
                    "candidates_pending": 5.0,
                    "daily_objectives_open": 0.0,
                },
                active=True,
            ),
            upsert_job(
                user_id=user_id,
                capteur="agenda",
                intervalle_s=300,
                seuils={"agenda_events_today": 0.0, "agenda_soon_h": 0.0},
                active=True,
            ),
            upsert_job(
                user_id=user_id,
                capteur="horloge",
                intervalle_s=300,
                seuils={"heure_bureau": 0.0},
                active=True,
            ),
        ]
        return {"ok": True, "jobs": jobs}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def seed_manual_rules(user_id: str | None = None) -> dict[str, Any]:
    """Installe les règles Phase 5 (idempotent)."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    created: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []
    jobs = _ensure_perception_jobs(uid)

    conn = get_connection()
    try:
        for rule in MANUAL_RULES:
            key = _fingerprint(rule)
            try:
                existing = _find_existing(conn, uid, rule)
                if existing:
                    skipped.append(key)
                    continue
            except Exception as exc:
                errors.append(f"{key}:lookup:{exc}")
                continue

            kwargs: dict[str, Any] = {
                "user_id": uid,
                "metrique": rule["metrique"],
                "seuil": float(rule["seuil"]),
                "action_kind": rule["action_kind"],
                "op": rule.get("op") or ">",
                "periodes": int(rule.get("periodes") or 1),
                "anti_spam_s": int(rule.get("anti_spam_s") or 300),
                "confiance": float(rule.get("confiance") or 0.85),
            }
            if rule["action_kind"] == "tool":
                kwargs["tool_name"] = rule["tool_name"]
                kwargs["args_json"] = _args_with_key(rule)
            else:
                kwargs["evenement"] = rule["evenement"]

            out = upsert_regle(**kwargs)
            if out.get("ok"):
                created.append(key)
            else:
                errors.append(f"{key}:{out.get('error')}")
    finally:
        conn.close()

    return {
        "ok": not errors,
        "user_id": uid,
        "created": created,
        "skipped": skipped,
        "errors": errors,
        "jobs": jobs,
        "catalog": [r["key"] for r in MANUAL_RULES],
    }


def list_manual_catalog() -> dict[str, Any]:
    return {
        "ok": True,
        "rules": [
            {
                "key": r["key"],
                "metrique": r["metrique"],
                "op": r.get("op", ">"),
                "seuil": r["seuil"],
                "action_kind": r["action_kind"],
                "tool_name": r.get("tool_name"),
                "evenement": r.get("evenement"),
            }
            for r in MANUAL_RULES
        ],
    }
