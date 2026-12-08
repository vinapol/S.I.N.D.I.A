"""Persistance des propositions d'auto-amélioration (HITL).

Accepter ne lance **aucun** export de patch : statut → accepted, Moïse
passe ensuite la proposition à Cursor. Décision liée au content_hash + user_id.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from self_improve.audit import append_audit
from self_improve.config import UserIdRequired, is_enabled, require_user_id
from self_improve.hitl_decisions import proposal_hash

_LOG = logging.getLogger("sindia.self_improve.proposals")

STATUTS = ("pending", "accepted", "rejected")

_LOCK = threading.Lock()
_memory: dict[str, dict[str, Any]] = {}
_backend = "auto"
_schema_ready = False

_ENSURE_SQL = """
CREATE TABLE IF NOT EXISTS self_proposals (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    cycle_id TEXT,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    content_hash TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary TEXT NOT NULL DEFAULT '',
    decided_by TEXT,
    decided_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS self_proposals_user_statut_idx
    ON self_proposals (user_id, statut, created_at DESC);
"""


def set_backend(mode: str) -> None:
    global _backend
    if mode not in ("auto", "memory"):
        raise ValueError(mode)
    _backend = mode


def backend() -> str:
    return _backend


def clear_memory() -> None:
    with _LOCK:
        _memory.clear()


def _use_memory() -> bool:
    if _backend == "memory":
        return True
    try:
        from world.monde_hitl import queue_backend

        return queue_backend() == "memory"
    except Exception:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pg():
    from db import get_connection

    return get_connection()


def _ensure(conn) -> None:
    global _schema_ready
    if _schema_ready:
        return
    conn.execute(_ENSURE_SQL)
    conn.commit()
    _schema_ready = True


def _row_public(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if isinstance(out.get("id"), uuid.UUID):
        out["id"] = str(out["id"])
    payload = out.get("payload")
    if isinstance(payload, str):
        try:
            out["payload"] = json.loads(payload)
        except Exception:
            out["payload"] = {}
    for key in ("created_at", "decided_at"):
        val = out.get(key)
        if isinstance(val, datetime):
            out[key] = val.isoformat()
    return out


def content_hash_of(
    payload: dict[str, Any] | None,
    *,
    summary: str = "",
    title: str = "",
) -> str:
    """Hash du contenu affiché (I15) : payload + titre + résumé."""
    body = payload or {}
    title_s = (title or body.get("title") or "")[:500]
    summary_s = (summary or body.get("summary") or "")[:500]
    return proposal_hash(
        {
            "payload": body,
            "title": title_s,
            "summary": summary_s,
        }
    )


def persist_proposal(
    user_id: str,
    payload: dict[str, Any],
    *,
    cycle_id: str | None = None,
    summary: str = "",
) -> dict[str, Any]:
    """Enregistre une proposition pending. Ne mute aucun fichier du dépôt."""
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}

    body = dict(payload or {})
    summary_s = (summary or body.get("summary") or "")[:500]
    title_s = str(body.get("title") or "")[:500]
    if not summary_s and title_s:
        summary_s = title_s
    ch = content_hash_of(body, summary=summary_s, title=title_s)
    pid = str(uuid.uuid4())
    now = _now()
    row = {
        "id": pid,
        "user_id": uid,
        "cycle_id": cycle_id,
        "statut": "pending",
        "content_hash": ch,
        "payload": body,
        "summary": summary_s,
        "decided_by": None,
        "decided_at": None,
        "created_at": now,
    }

    with _LOCK:
        _memory[pid] = dict(row)

    if _use_memory():
        return {"ok": True, "proposal": _row_public(row), "store": "memory"}

    try:
        conn = _pg()
    except Exception:
        return {"ok": True, "proposal": _row_public(row), "store": "memory"}

    try:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO self_proposals (
                id, user_id, cycle_id, statut, content_hash, payload,
                summary, decided_by, decided_at, created_at
            ) VALUES (
                %s::uuid, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s
            )
            """,
            (
                pid, uid, cycle_id, "pending", ch,
                json.dumps(body, ensure_ascii=False, default=str),
                row["summary"], None, None, now,
            ),
        )
        conn.commit()
        return {"ok": True, "proposal": _row_public(row), "store": "postgres"}
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        _LOG.warning("persist proposal failed: %s", type(exc).__name__)
        return {"ok": True, "proposal": _row_public(row), "store": "memory"}
    finally:
        conn.close()


def list_proposals(
    user_id: str,
    *,
    statut: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "items": [], "error": "user_id_required"}
    lim = max(1, min(200, int(limit)))

    if _backend == "memory" or _use_memory():
        with _LOCK:
            rows = [r for r in _memory.values() if r.get("user_id") == uid]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        rows.sort(key=lambda r: r.get("created_at") or _now(), reverse=True)
        return {
            "ok": True,
            "items": [_row_public(r) for r in rows[:lim]],
            "store": "memory",
        }

    try:
        conn = _pg()
    except Exception:
        with _LOCK:
            rows = [r for r in _memory.values() if r.get("user_id") == uid]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        rows.sort(key=lambda r: r.get("created_at") or _now(), reverse=True)
        return {
            "ok": True,
            "items": [_row_public(r) for r in rows[:lim]],
            "store": "memory",
        }

    try:
        _ensure(conn)
        if statut:
            rows = conn.execute(
                """
                SELECT * FROM self_proposals
                WHERE user_id = %s AND statut = %s
                ORDER BY created_at DESC LIMIT %s
                """,
                (uid, statut, lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM self_proposals
                WHERE user_id = %s
                ORDER BY created_at DESC LIMIT %s
                """,
                (uid, lim),
            ).fetchall()
        return {
            "ok": True,
            "items": [_row_public(dict(r)) for r in rows],
            "store": "postgres",
        }
    except Exception as exc:
        _LOG.warning("list proposals failed: %s", type(exc).__name__)
        return {"ok": False, "items": [], "error": "list_failed"}
    finally:
        conn.close()


def get_proposal(user_id: str, proposal_id: str) -> dict[str, Any] | None:
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return None
    pid = str(proposal_id)

    with _LOCK:
        row = _memory.get(pid)
        if row and row.get("user_id") == uid:
            return _row_public(row)

    if _use_memory():
        return None

    try:
        conn = _pg()
    except Exception:
        return None
    try:
        _ensure(conn)
        found = conn.execute(
            "SELECT * FROM self_proposals WHERE id = %s::uuid AND user_id = %s",
            (pid, uid),
        ).fetchone()
        return _row_public(dict(found)) if found else None
    except Exception:
        return None
    finally:
        conn.close()


def decide_proposal(
    user_id: str,
    proposal_id: str,
    *,
    accept: bool,
    content_hash: str,
) -> dict[str, Any]:
    """Accepte ou refuse. Lié au hash + user_id. Aucun export_patch.

    Postgres est la source de vérité quand disponible
    (``UPDATE … WHERE pending AND content_hash RETURNING``) ;
    le cache mémoire / l'audit ne sont mis à jour qu'après succès.
    """
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}

    expected = (content_hash or "").strip()
    if not expected:
        return {"ok": False, "error": "content_hash_required"}
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected.lower()):
        return {"ok": False, "error": "content_hash_invalid"}

    pid = str(proposal_id)
    new_statut = "accepted" if accept else "rejected"
    now = _now()

    def _audit(row: dict[str, Any]) -> None:
        append_audit(
            "hitl_decision",
            user_id=uid,
            cycle_id=row.get("cycle_id"),
            payload={
                "kind": "self_proposal_decide",
                "proposal_id": pid,
                "statut": new_statut,
                "content_hash": expected,
                "export_patch": False,
            },
        )

    # Mémoire pure (tests) — toujours sous lock local.
    if _backend == "memory" or _use_memory():
        with _LOCK:
            mem = _memory.get(pid)
            if mem is None:
                return {"ok": False, "error": "not_found"}
            if mem.get("user_id") != uid:
                return {"ok": False, "error": "user_mismatch"}
            if mem.get("statut") != "pending":
                return {
                    "ok": False,
                    "error": "already_decided",
                    "statut": mem.get("statut"),
                }
            stored = (mem.get("content_hash") or "").strip().lower()
            if stored != expected.lower():
                return {"ok": False, "error": "hash_mismatch"}
            mem["statut"] = new_statut
            mem["decided_by"] = uid
            mem["decided_at"] = now
            out_row = dict(mem)
        _audit(out_row)
        return {"ok": True, "proposal": _row_public(out_row), "store": "memory"}

    # PG source de vérité
    try:
        conn = _pg()
    except Exception:
        # Fallback mémoire si PG down et entrée déjà en cache
        with _LOCK:
            mem = _memory.get(pid)
            if mem is None:
                return {"ok": False, "error": "db_unavailable"}
            if mem.get("user_id") != uid:
                return {"ok": False, "error": "user_mismatch"}
            if mem.get("statut") != "pending":
                return {
                    "ok": False,
                    "error": "already_decided",
                    "statut": mem.get("statut"),
                }
            stored = (mem.get("content_hash") or "").strip().lower()
            if stored != expected.lower():
                return {"ok": False, "error": "hash_mismatch"}
            mem["statut"] = new_statut
            mem["decided_by"] = uid
            mem["decided_at"] = now
            out_row = dict(mem)
        _audit(out_row)
        return {"ok": True, "proposal": _row_public(out_row), "store": "memory"}

    try:
        _ensure(conn)
        updated = conn.execute(
            """
            UPDATE self_proposals
            SET statut = %s, decided_by = %s, decided_at = %s
            WHERE id = %s::uuid AND user_id = %s
              AND statut = 'pending' AND content_hash = %s
            RETURNING *
            """,
            (new_statut, uid, now, pid, uid, expected),
        ).fetchone()
        if updated:
            conn.commit()
            row = dict(updated)
            with _LOCK:
                _memory[pid] = row
            _audit(row)
            return {
                "ok": True,
                "proposal": _row_public(row),
                "store": "postgres",
            }

        # Diagnostiquer sans muter
        found = conn.execute(
            "SELECT * FROM self_proposals WHERE id = %s::uuid AND user_id = %s",
            (pid, uid),
        ).fetchone()
        conn.rollback()
        if not found:
            return {"ok": False, "error": "not_found"}
        row = dict(found)
        if row.get("statut") != "pending":
            return {
                "ok": False,
                "error": "already_decided",
                "statut": row.get("statut"),
            }
        stored = (row.get("content_hash") or "").strip().lower()
        if stored != expected.lower():
            return {"ok": False, "error": "hash_mismatch"}
        return {"ok": False, "error": "already_decided"}
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        _LOG.warning("decide proposal failed: %s", type(exc).__name__)
        return {"ok": False, "error": "decide_failed"}
    finally:
        conn.close()
