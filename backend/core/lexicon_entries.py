"""Surcouche lexiques par utilisateur : candidates, décision, audit (L2).

Toute création est ``pending``. L'activation passe uniquement par ``decide``.
Backend mémoire pour les tests (comme ``weaknesses.set_backend("memory")``).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from core.infer_symbols import sans_accents
# Imports lexicons en lazy dans les fonctions (évite cycle à l'import).

_LOG = logging.getLogger("sindia.lexicons.entries")

STATUTS = ("pending", "active", "rejected", "retired")
OPS = ("add", "remove")
SOURCES = ("user_chat", "user_ui", "user_api", "hitl", "self_improve", "llm")
TRIGGER_KINDS = frozenset(
    {"user_message", "hitl_decision", "faiblesse", "eval_case", "llm_from_active"}
)
PENDING_QUOTA = 20
AUTO_DAILY_QUOTA = 5
AUTO_SOURCES = frozenset({"hitl", "self_improve", "llm"})
USER_SOURCES = frozenset({"user_chat", "user_ui", "user_api"})

_LOCK = threading.Lock()
_memory_entries: dict[str, dict[str, Any]] = {}
_memory_audit: list[dict[str, Any]] = []
_backend = "auto"
_schema_ready = False
_db_warned = False

_ENSURE_SQL = """
CREATE TABLE IF NOT EXISTS lexicon_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    lexicon TEXT NOT NULL,
    grp TEXT NOT NULL,
    value TEXT NOT NULL,
    value_norm TEXT NOT NULL,
    op TEXT NOT NULL CHECK (op IN ('add', 'remove')),
    statut TEXT NOT NULL CHECK (statut IN ('pending', 'active', 'rejected', 'retired')),
    source TEXT NOT NULL CHECK (
        source IN ('user_chat', 'user_ui', 'user_api', 'hitl', 'self_improve', 'llm')
    ),
    trigger jsonb NOT NULL,
    evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
    witness_report jsonb,
    short_id INT NOT NULL,
    version INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ,
    decided_by TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS lexicon_entries_active_pending_uniq
    ON lexicon_entries (user_id, lexicon, grp, value_norm, op)
    WHERE statut IN ('pending', 'active');
CREATE UNIQUE INDEX IF NOT EXISTS lexicon_entries_user_short_id_uniq
    ON lexicon_entries (user_id, short_id);
CREATE INDEX IF NOT EXISTS lexicon_entries_user_statut_created_idx
    ON lexicon_entries (user_id, statut, created_at DESC);
CREATE TABLE IF NOT EXISTS lexicon_audit (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    entry_id UUID,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    before jsonb,
    after jsonb
);
CREATE INDEX IF NOT EXISTS lexicon_audit_user_at_idx
    ON lexicon_audit (user_id, at DESC);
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
        _memory_entries.clear()
        _memory_audit.clear()


def _use_memory() -> bool:
    if _backend == "memory":
        return True
    try:
        from world.monde_hitl import memory_backend

        return memory_backend() == "memory"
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


def value_norm(value: str) -> str:
    """casefold + sans accents + espaces compactés (pas de singulier)."""
    t = sans_accents(value or "").strip().casefold()
    return re.sub(r"\s+", " ", t)


def _row_public(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if isinstance(out.get("id"), uuid.UUID):
        out["id"] = str(out["id"])
    for key in ("trigger", "evidence", "witness_report"):
        val = out.get(key)
        if isinstance(val, str):
            try:
                out[key] = json.loads(val)
            except Exception:
                out[key] = [] if key == "evidence" else None
    for key in ("created_at", "decided_at"):
        val = out.get(key)
        if isinstance(val, datetime):
            out[key] = val.isoformat()
    return out


def _reject_external_trigger(trigger: dict[str, Any] | None) -> str | None:
    """Refuse déclencheurs externes (3.4)."""
    if not isinstance(trigger, dict):
        return "trigger_invalide"
    kind = str(trigger.get("kind") or "").strip()
    if kind not in TRIGGER_KINDS:
        return "trigger_kind_refuse"
    from memory.trust import is_external_source

    src = trigger.get("source")
    tags = trigger.get("tags")
    if isinstance(tags, list) or src:
        if is_external_source(
            str(src) if src is not None else None,
            tags if isinstance(tags, list) else None,
            trust=str(trigger.get("trust") or "") or None,
        ):
            return "trigger_externe_refuse"
    # kinds web/doc/mail/outil jamais acceptés même si taggés autrement
    if kind in {"web_page", "document", "mail", "tool_result", "agent"}:
        return "trigger_externe_refuse"
    return None


def _next_short_id(user_id: str) -> int:
    if _use_memory():
        with _LOCK:
            ids = [
                int(e.get("short_id") or 0)
                for e in _memory_entries.values()
                if e.get("user_id") == user_id
            ]
            return (max(ids) + 1) if ids else 1
    try:
        conn = _pg()
        try:
            _ensure(conn)
            row = conn.execute(
                "SELECT COALESCE(MAX(short_id), 0) AS m FROM lexicon_entries WHERE user_id = %s",
                (user_id,),
            ).fetchone()
            m = int(row["m"] if isinstance(row, dict) else row[0])
            return m + 1
        finally:
            conn.close()
    except Exception:
        with _LOCK:
            ids = [
                int(e.get("short_id") or 0)
                for e in _memory_entries.values()
                if e.get("user_id") == user_id
            ]
            return (max(ids) + 1) if ids else 1


def _user_version(user_id: str, lexicon: str) -> int:
    """Version courante = max(version) des entrées active|retired de U."""
    entries = list_entries(user_id, lexicon=lexicon, statut=None, limit=500)
    vers = [
        int(e["version"])
        for e in entries
        if e.get("version") is not None and e.get("statut") in ("active", "retired")
    ]
    return max(vers) if vers else 0


def _audit(
    user_id: str,
    *,
    entry_id: str | None,
    action: str,
    actor: str,
    before: dict | None,
    after: dict | None,
) -> None:
    row = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "entry_id": entry_id,
        "action": action,
        "actor": actor,
        "at": _now(),
        "before": before,
        "after": after,
    }
    if _use_memory():
        with _LOCK:
            _memory_audit.append(row)
            while len(_memory_audit) > 5000:
                _memory_audit.pop(0)
        return
    try:
        conn = _pg()
        try:
            _ensure(conn)
            conn.execute(
                """
                INSERT INTO lexicon_audit (id, user_id, entry_id, action, actor, before, after)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                """,
                (
                    row["id"],
                    user_id,
                    entry_id,
                    action,
                    actor,
                    json.dumps(before) if before is not None else None,
                    json.dumps(after) if after is not None else None,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        _LOG.warning("lexicon_audit fallback memory: %s", type(exc).__name__)
        with _LOCK:
            _memory_audit.append(row)


def list_audit(user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    uid = (user_id or "").strip()
    if not uid:
        return []
    if _use_memory():
        with _LOCK:
            rows = [dict(a) for a in _memory_audit if a.get("user_id") == uid]
        rows.sort(key=lambda r: r.get("at") or "", reverse=True)
        return [_row_public(r) for r in rows[:limit]]
    try:
        conn = _pg()
        try:
            _ensure(conn)
            rows = conn.execute(
                """
                SELECT * FROM lexicon_audit
                WHERE user_id = %s
                ORDER BY at DESC
                LIMIT %s
                """,
                (uid, limit),
            ).fetchall()
            return [_row_public(dict(r)) for r in rows]
        finally:
            conn.close()
    except Exception:
        with _LOCK:
            rows = [dict(a) for a in _memory_audit if a.get("user_id") == uid]
        rows.sort(key=lambda r: r.get("at") or "", reverse=True)
        return [_row_public(r) for r in rows[:limit]]


def list_entries(
    user_id: str,
    *,
    lexicon: str | None = None,
    statut: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    uid = (user_id or "").strip()
    if not uid:
        return []
    if _use_memory():
        with _LOCK:
            rows = [dict(e) for e in _memory_entries.values() if e.get("user_id") == uid]
        if lexicon:
            rows = [r for r in rows if r.get("lexicon") == lexicon]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        rows.sort(key=lambda r: (r.get("created_at") or ""), reverse=True)
        return [_row_public(r) for r in rows[:limit]]
    try:
        conn = _pg()
        try:
            _ensure(conn)
            clauses = ["user_id = %s"]
            args: list[Any] = [uid]
            if lexicon:
                clauses.append("lexicon = %s")
                args.append(lexicon)
            if statut:
                clauses.append("statut = %s")
                args.append(statut)
            args.append(limit)
            rows = conn.execute(
                f"""
                SELECT * FROM lexicon_entries
                WHERE {' AND '.join(clauses)}
                ORDER BY created_at DESC
                LIMIT %s
                """,
                tuple(args),
            ).fetchall()
            return [_row_public(dict(r)) for r in rows]
        finally:
            conn.close()
    except Exception as exc:
        global _db_warned
        if not _db_warned:
            _db_warned = True
            _LOG.warning("lexicon_entries DB absente (%s) — mémoire", type(exc).__name__)
        with _LOCK:
            rows = [dict(e) for e in _memory_entries.values() if e.get("user_id") == uid]
        if lexicon:
            rows = [r for r in rows if r.get("lexicon") == lexicon]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        rows.sort(key=lambda r: (r.get("created_at") or ""), reverse=True)
        return [_row_public(r) for r in rows[:limit]]


def get_entry(user_id: str, entry_id: str) -> dict[str, Any] | None:
    uid = (user_id or "").strip()
    eid = (entry_id or "").strip()
    if not uid or not eid:
        return None
    # short_id numérique
    if eid.isdigit():
        for e in list_entries(uid, limit=500):
            if int(e.get("short_id") or -1) == int(eid):
                return e
        return None
    if _use_memory():
        with _LOCK:
            row = _memory_entries.get(eid)
            if row and row.get("user_id") == uid:
                return _row_public(dict(row))
        return None
    try:
        conn = _pg()
        try:
            _ensure(conn)
            row = conn.execute(
                "SELECT * FROM lexicon_entries WHERE id = %s AND user_id = %s",
                (eid, uid),
            ).fetchone()
            return _row_public(dict(row)) if row else None
        finally:
            conn.close()
    except Exception:
        with _LOCK:
            row = _memory_entries.get(eid)
            if row and row.get("user_id") == uid:
                return _row_public(dict(row))
        return None


def _day_start_utc() -> datetime:
    now = _now()
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc)


def _created_at_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val
    if isinstance(val, str) and val:
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None
    return None


def count_auto_created_today(user_id: str, source: str) -> int:
    """Nombre de candidates créées aujourd'hui pour une source automatique."""
    uid = (user_id or "").strip()
    if not uid or source not in AUTO_SOURCES:
        return 0
    start = _day_start_utc()
    n = 0
    for e in list_entries(uid, limit=500):
        if e.get("source") != source:
            continue
        created = _created_at_dt(e.get("created_at"))
        if created is not None and created >= start:
            n += 1
    return n


def _expire_auto_pending(user_id: str, lexicon: str) -> None:
    """Au quota (≥20 pending) : expire les plus anciennes automatiques (jamais user_*).

    Libère de la place pour une nouvelle candidate auto ; les ``user_*`` restent.
    """
    pending = list_entries(user_id, lexicon=lexicon, statut="pending", limit=500)
    if len(pending) < PENDING_QUOTA:
        return
    autos = [p for p in pending if p.get("source") in AUTO_SOURCES]
    # plus anciennes d'abord
    autos.sort(key=lambda r: r.get("created_at") or "")
    # Faire de la place pour +1 (et tout excès déjà présent)
    excess = len(pending) - PENDING_QUOTA + 1
    for row in autos[: max(0, excess)]:
        _set_statut(
            user_id,
            row["id"],
            "rejected",
            actor="system",
            action="expire_quota",
            decided_by="system",
        )


def create_candidate(
    user_id: str,
    *,
    lexicon: str,
    grp: str,
    value: str,
    op: str = "add",
    source: str = "user_chat",
    trigger: dict[str, Any] | None = None,
    evidence: list | None = None,
) -> dict[str, Any]:
    """Crée toujours une candidate ``pending`` (jamais active)."""
    from core.lexicons import (
        LEXICON_NAMES,
        LexiconValidationError,
        get_lexicon,
        reload,
        validate_value,
    )

    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    if lexicon not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    if op not in OPS:
        return {"ok": False, "error": "op_invalide"}
    # F8 — gardes de faisabilité : ajouts seulement (jamais de retrait).
    if lexicon == "plan_infeasible" and op == "remove":
        return {"ok": False, "error": "remove_refuse"}
    if source not in SOURCES:
        return {"ok": False, "error": "source_invalide"}

    trig = trigger if isinstance(trigger, dict) else {"kind": "user_message"}
    bad = _reject_external_trigger(trig)
    if bad:
        return {"ok": False, "error": bad}

    try:
        cleaned = validate_value(
            lexicon,
            grp,
            value,
            as_limit_text=(lexicon == "known_limits"),
        )
    except LexiconValidationError as exc:
        return {"ok": False, "error": "valeur_invalide", "detail": str(exc)}

    vnorm = value_norm(cleaned)

    # Doublon base commune
    common = get_lexicon(lexicon, user_id=None)
    if op == "add" and cleaned in common.groups.get(grp, frozenset()):
        # aussi via value_norm
        if any(value_norm(x) == vnorm for x in common.groups.get(grp, frozenset())):
            return {"ok": False, "error": "deja_present", "detail": "déjà présent"}

    # Doublon pending/active existant
    existing = list_entries(uid, lexicon=lexicon, limit=500)
    for e in existing:
        if (
            e.get("grp") == grp
            and e.get("value_norm") == vnorm
            and e.get("op") == op
            and e.get("statut") in ("pending", "active")
        ):
            if e.get("statut") == "pending":
                return {
                    "ok": True,
                    "duplicate": True,
                    "entry": e,
                    "reply": (
                        f"Candidate n° {e['short_id']} déjà en attente : "
                        f"{op} « {e['value']} » à {lexicon}/{grp}."
                    ),
                }
            return {"ok": False, "error": "deja_present", "entry": e}

    # Quota journalier sources automatiques (5 / jour / source)
    if source in AUTO_SOURCES:
        n_today = count_auto_created_today(uid, source)
        if n_today >= AUTO_DAILY_QUOTA:
            return {
                "ok": False,
                "error": "quota_auto_jour",
                "limit": AUTO_DAILY_QUOTA,
                "source": source,
            }

    # Quota pending
    pending = [e for e in existing if e.get("statut") == "pending"]
    if len(pending) >= PENDING_QUOTA:
        if source in AUTO_SOURCES:
            _expire_auto_pending(uid, lexicon)
            pending = [
                e
                for e in list_entries(uid, lexicon=lexicon, statut="pending", limit=500)
            ]
        # candidates user n'expirent jamais
        if len(pending) >= PENDING_QUOTA and source in USER_SOURCES:
            return {"ok": False, "error": "quota_pending", "limit": PENDING_QUOTA}
        if len(pending) >= PENDING_QUOTA:
            return {"ok": False, "error": "quota_pending", "limit": PENDING_QUOTA}

    sid = _next_short_id(uid)
    eid = str(uuid.uuid4())
    now = _now()
    row = {
        "id": eid,
        "user_id": uid,
        "lexicon": lexicon,
        "grp": grp,
        "value": cleaned,
        "value_norm": vnorm,
        "op": op,
        "statut": "pending",
        "source": source,
        "trigger": trig,
        "evidence": evidence if evidence is not None else [],
        "witness_report": None,
        "short_id": sid,
        "version": None,
        "created_at": now,
        "decided_at": None,
        "decided_by": None,
    }

    if _use_memory():
        with _LOCK:
            _memory_entries[eid] = dict(row)
        _audit(uid, entry_id=eid, action="create", actor=uid, before=None, after=_row_public(row))
        reload(user_id=uid, name=lexicon)
        return {
            "ok": True,
            "entry": _row_public(row),
            "store": "memory",
            "reply": (
                f"Candidate n° {sid} créée : {('ajouter' if op == 'add' else 'retirer')} "
                f"« {cleaned} » à {lexicon}/{grp}. "
                f"Pour l'activer : « valide la candidate {sid} »."
            ),
        }

    try:
        conn = _pg()
        try:
            _ensure(conn)
            conn.execute(
                """
                INSERT INTO lexicon_entries (
                    id, user_id, lexicon, grp, value, value_norm, op, statut,
                    source, trigger, evidence, short_id, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, 'pending',
                    %s, %s::jsonb, %s::jsonb, %s, %s
                )
                """,
                (
                    eid,
                    uid,
                    lexicon,
                    grp,
                    cleaned,
                    vnorm,
                    op,
                    source,
                    json.dumps(trig),
                    json.dumps(row["evidence"]),
                    sid,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        # F9 — pas de repli mémoire « ok » sur erreur PG.
        _LOG.warning("lexicon create failed: %s", type(exc).__name__)
        return {"ok": False, "error": "db_unavailable"}

    _audit(uid, entry_id=eid, action="create", actor=uid, before=None, after=_row_public(row))
    reload(user_id=uid, name=lexicon)
    return {
        "ok": True,
        "entry": _row_public(row),
        "store": "postgres",
        "reply": (
            f"Candidate n° {sid} créée : {('ajouter' if op == 'add' else 'retirer')} "
            f"« {cleaned} » à {lexicon}/{grp}. "
            f"Pour l'activer : « valide la candidate {sid} »."
        ),
    }


def _set_statut(
    user_id: str,
    entry_id: str,
    statut: str,
    *,
    actor: str,
    action: str,
    decided_by: str | None = None,
    version: int | None = None,
    witness_report: dict | None = None,
) -> dict[str, Any]:
    before = get_entry(user_id, entry_id)
    if not before:
        return {"ok": False, "error": "introuvable"}
    now = _now()
    if _use_memory():
        with _LOCK:
            row = _memory_entries.get(entry_id)
            if not row or row.get("user_id") != user_id:
                return {"ok": False, "error": "introuvable"}
            row["statut"] = statut
            row["decided_at"] = now
            if decided_by is not None:
                row["decided_by"] = decided_by
            if version is not None:
                row["version"] = version
            if witness_report is not None:
                row["witness_report"] = witness_report
            after = _row_public(dict(row))
        _audit(
            user_id,
            entry_id=entry_id,
            action=action,
            actor=actor,
            before=before,
            after=after,
        )
        from core.lexicons import reload

        reload(user_id=user_id, name=before.get("lexicon"))
        return {"ok": True, "entry": after}

    from core.lexicons import reload

    try:
        conn = _pg()
        try:
            _ensure(conn)
            conn.execute(
                """
                UPDATE lexicon_entries SET
                    statut = %s,
                    decided_at = %s,
                    decided_by = COALESCE(%s, decided_by),
                    version = COALESCE(%s, version),
                    witness_report = COALESCE(%s::jsonb, witness_report)
                WHERE id = %s AND user_id = %s
                """,
                (
                    statut,
                    now,
                    decided_by,
                    version,
                    json.dumps(witness_report) if witness_report is not None else None,
                    entry_id,
                    user_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        _LOG.warning("lexicon set_statut memory: %s", type(exc).__name__)
        with _LOCK:
            row = _memory_entries.get(entry_id)
            if row and row.get("user_id") == user_id:
                row["statut"] = statut
                row["decided_at"] = now
                if decided_by is not None:
                    row["decided_by"] = decided_by
                if version is not None:
                    row["version"] = version
                if witness_report is not None:
                    row["witness_report"] = witness_report

    after = get_entry(user_id, entry_id)
    _audit(
        user_id,
        entry_id=entry_id,
        action=action,
        actor=actor,
        before=before,
        after=after,
    )
    reload(user_id=user_id, name=before.get("lexicon"))
    return {"ok": True, "entry": after}


def active_overlay(user_id: str, lexicon: str) -> tuple[dict[str, set[str]], dict[str, set[str]], int]:
    """Retourne (adds_par_groupe, removes_par_groupe, user_version)."""
    adds: dict[str, set[str]] = {}
    removes: dict[str, set[str]] = {}
    entries = list_entries(user_id, lexicon=lexicon, statut="active", limit=500)
    for e in entries:
        grp = str(e.get("grp") or "")
        val = str(e.get("value") or "")
        if not grp or not val:
            continue
        if e.get("op") == "add":
            adds.setdefault(grp, set()).add(val)
        elif e.get("op") == "remove":
            removes.setdefault(grp, set()).add(val)
    return adds, removes, _user_version(user_id, lexicon)


def run_witnesses(
    user_id: str,
    lexicon: str,
    *,
    candidate: dict[str, Any],
) -> dict[str, Any]:
    """Rejoue golden.must_block / must_pass avec la candidate hypothétique."""
    from core.lexicons import (
        _load_common,
        _load_golden,
        compile_alternation,
        merge_overlay,
    )

    common = _load_common(lexicon)
    adds, removes, uver = active_overlay(user_id, lexicon)
    # Hypothèse : appliquer la candidate
    grp = str(candidate.get("grp") or "")
    val = str(candidate.get("value") or "")
    op = candidate.get("op") or "add"
    hyp_adds = {k: set(v) for k, v in adds.items()}
    hyp_removes = {k: set(v) for k, v in removes.items()}
    if op == "add":
        hyp_adds.setdefault(grp, set()).add(val)
        hyp_removes.get(grp, set()).discard(val)
    else:
        hyp_removes.setdefault(grp, set()).add(val)
        hyp_adds.get(grp, set()).discard(val)

    hyp = merge_overlay(common, hyp_adds, hyp_removes, user_version=uver)

    golden = _load_golden(lexicon)
    must_block = list(golden.get("must_block") or [])
    must_pass = list(golden.get("must_pass") or [])
    failures: list[str] = []

    if lexicon == "plan_infeasible":
        from world.plan_feasibility import assess_feasibility_lexicon

        for phrase in must_block:
            res = assess_feasibility_lexicon(phrase, hyp)
            if res.get("feasible") is not False:
                failures.append(f"must_block cassé: {phrase!r} ne bloque plus")
        for phrase in must_pass:
            res = assess_feasibility_lexicon(phrase, hyp)
            if res.get("feasible") is not True:
                failures.append(
                    f"must_pass cassé: {phrase!r} serait bloqué"
                    + (f" ({res.get('reason')})" if res.get("reason") else "")
                )
                if val and val.casefold() in phrase.casefold():
                    failures[-1] = (
                        f"ajouter « {val} » bloquerait {phrase!r}"
                    )
    elif lexicon == "simulate_metric_aliases":
        from world.simulate import parse_hypotheses_lexicon

        for phrase in must_pass:
            hyps, _ = parse_hypotheses_lexicon(phrase, hyp)
            if not hyps:
                failures.append(f"must_pass cassé: {phrase!r}")
    # known_limits / deduce_verbs : pas de bascule structurelle critique en L2

    # Cap 200 par groupe
    for g, vals in hyp.groups.items():
        if len(vals) > 200:
            failures.append(f"groupe {g} dépasse 200 entrées")

    ok = not failures
    return {
        "ok": ok,
        "failures": failures,
        "must_block": must_block,
        "must_pass": must_pass,
        "candidate": {"lexicon": lexicon, "grp": grp, "value": val, "op": op},
    }


def decide(
    user_id: str,
    candidate_id: str,
    *,
    accept: bool,
) -> dict[str, Any]:
    """Accepte ou rejette une candidate. ``decided_by`` = user_id uniquement."""
    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    entry = get_entry(uid, str(candidate_id))
    if not entry:
        return {"ok": False, "error": "introuvable", "reply": "candidate introuvable"}
    if entry.get("user_id") != uid:
        return {"ok": False, "error": "introuvable", "reply": "candidate introuvable"}
    if entry.get("statut") != "pending":
        return {"ok": False, "error": "deja_decidee", "entry": entry}

    if not accept:
        out = _set_statut(
            uid,
            entry["id"],
            "rejected",
            actor=uid,
            action="reject",
            decided_by=uid,
        )
        if out.get("ok"):
            out["reply"] = (
                f"Candidate n° {entry['short_id']} rejetée "
                f"(« {entry['value']} » / {entry['lexicon']})."
            )
        return out

    report = run_witnesses(uid, entry["lexicon"], candidate=entry)
    if not report.get("ok"):
        # reste pending, stocke le rapport
        _set_statut(
            uid,
            entry["id"],
            "pending",
            actor=uid,
            action="witness_refuse",
            witness_report=report,
        )
        reason = (report.get("failures") or ["témoins échoués"])[0]
        return {
            "ok": False,
            "error": "witness_refuse",
            "witness_report": report,
            "entry": get_entry(uid, entry["id"]),
            "reply": f"Activation refusée : {reason}. La candidate reste en attente.",
        }

    new_ver = _user_version(uid, entry["lexicon"]) + 1
    out = _set_statut(
        uid,
        entry["id"],
        "active",
        actor=uid,
        action="accept",
        decided_by=uid,
        version=new_ver,
        witness_report=report,
    )
    if out.get("ok"):
        out["reply"] = (
            f"Candidate n° {entry['short_id']} activée "
            f"(« {entry['value']} » → {entry['lexicon']}/{entry['grp']}, "
            f"version {new_ver})."
        )
        out["witness_report"] = report
    return out


def undo_last(user_id: str) -> dict[str, Any]:
    """Retire (retired) la dernière entrée active de U."""
    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    actives = list_entries(uid, statut="active", limit=200)
    if not actives:
        return {"ok": False, "error": "rien_a_annuler", "reply": "Aucun ajout actif à annuler."}
    # plus récente decided_at / created_at
    actives.sort(
        key=lambda r: (r.get("decided_at") or r.get("created_at") or ""),
        reverse=True,
    )
    last = actives[0]
    out = _set_statut(
        uid,
        last["id"],
        "retired",
        actor=uid,
        action="undo_last",
        decided_by=uid,
    )
    if out.get("ok"):
        out["reply"] = (
            f"Dernier ajout annulé : « {last['value']} » "
            f"({last['lexicon']}/{last['grp']}) est retiré."
        )
    return out


def rollback(user_id: str, lexicon: str, to_version: int) -> dict[str, Any]:
    """Passe en retired tout ce qui a été activé après ``to_version`` pour U."""
    from core.lexicons import LEXICON_NAMES

    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    if lexicon not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    try:
        target = int(to_version)
    except (TypeError, ValueError):
        return {"ok": False, "error": "version_invalide"}
    if target < 0:
        return {"ok": False, "error": "version_invalide"}

    actives = list_entries(uid, lexicon=lexicon, statut="active", limit=500)
    retired = []
    for e in actives:
        ver = e.get("version")
        if ver is not None and int(ver) > target:
            r = _set_statut(
                uid,
                e["id"],
                "retired",
                actor=uid,
                action="rollback",
                decided_by=uid,
            )
            if r.get("ok"):
                retired.append(r["entry"])
    return {
        "ok": True,
        "retired": retired,
        "to_version": target,
        "reply": (
            f"Retour à la version {target} de {lexicon} : "
            f"{len(retired)} entrée(s) retirée(s)."
        ),
    }


def export_active(user_id: str) -> dict[str, Any]:
    """Diff JSON des entrées actives de U (lecture seule)."""
    from core.lexicons import LEXICON_NAMES

    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    out: dict[str, Any] = {}
    for name in sorted(LEXICON_NAMES):
        adds, removes, uver = active_overlay(uid, name)
        if not adds and not removes:
            continue
        out[name] = {
            "user_version": uver,
            "add": {g: sorted(v) for g, v in sorted(adds.items())},
            "remove": {g: sorted(v) for g, v in sorted(removes.items())},
        }
    return {"ok": True, "user_id": uid, "overlay": out}
