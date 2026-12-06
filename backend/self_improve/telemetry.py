"""S1 — self-telemetry : traces d'observation (jamais le texte brut)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from self_improve.config import (
    SELF_TRACES_DEFAULT_CONFIDENCE,
    SELF_TRACES_TTL_DAYS,
    UserIdRequired,
    is_enabled,
    refresh,
    require_user_id,
)

_LOCK = threading.Lock()
_memory: list[dict[str, Any]] = []
_backend = "auto"  # auto | memory
_schema_ready = False
_MEMORY_MAX = 2000

_ENSURE_SQL = """
CREATE TABLE IF NOT EXISTS self_traces (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    step TEXT NOT NULL,
    latency_ms DOUBLE PRECISION,
    outcome_class TEXT,
    module TEXT,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    source TEXT NOT NULL DEFAULT 'telemetry',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ttl_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS self_traces_user_obs_idx
    ON self_traces (user_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS self_traces_ttl_idx
    ON self_traces (ttl_at);
"""

# Liste blanche de clés scalaires autorisées dans summary (récursive).
_ALLOWED_SUMMARY_KEYS = frozenset({
    "action",
    "surprise_bits",
    "n_confirmed",
    "n_contradicted",
    "side_effects",
    "basis",
    "n",
    "count",
    "error_type",
    "module",
    "step",
    "outcome_class",
    "latency_ms",
    "score",
    "delta",
    "ok",
    "status",
    "kind",
    "ratio",
    "threshold",
    "chars",
    "_truncated",
})
_ALLOWED_SUMMARY_SCALAR = (bool, int, float, type(None))


def _memory_append(row: dict[str, Any]) -> None:
    """Ajoute en mémoire avec plafond (évince le plus ancien)."""
    with _LOCK:
        _memory.append(dict(row))
        overflow = len(_memory) - _MEMORY_MAX
        if overflow > 0:
            del _memory[:overflow]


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


def _pg():
    from db import get_connection

    return get_connection()


def _ensure_schema(conn) -> None:
    global _schema_ready
    if _schema_ready:
        return
    conn.execute(_ENSURE_SQL)
    conn.commit()
    _schema_ready = True


def _sanitize_summary(summary: dict[str, Any] | None, *, depth: int = 0) -> dict[str, Any]:
    """Liste blanche de clés/types scalaires, récursion — jamais de texte libre."""
    if depth > 4 or not isinstance(summary, dict):
        return {}
    out: dict[str, Any] = {}
    for key, val in (summary or {}).items():
        k = str(key)
        if k.casefold() not in _ALLOWED_SUMMARY_KEYS and k not in _ALLOWED_SUMMARY_KEYS:
            continue
        if isinstance(val, _ALLOWED_SUMMARY_SCALAR):
            if isinstance(val, float) and (val != val):  # NaN
                continue
            out[k] = val
        elif isinstance(val, str):
            # Chaînes courtes uniquement pour clés enum-like (action, status, …)
            if len(val) > 64:
                continue
            out[k] = val
        elif isinstance(val, dict):
            nested = _sanitize_summary(val, depth=depth + 1)
            if nested:
                out[k] = nested
        elif isinstance(val, list):
            cleaned: list[Any] = []
            for item in val[:20]:
                if isinstance(item, _ALLOWED_SUMMARY_SCALAR):
                    cleaned.append(item)
                elif isinstance(item, str) and len(item) <= 64:
                    cleaned.append(item)
                elif isinstance(item, dict):
                    nested = _sanitize_summary(item, depth=depth + 1)
                    if nested:
                        cleaned.append(nested)
            if cleaned:
                out[k] = cleaned
    return out


def observation_atom(
    *,
    module: str,
    step: str,
    outcome_class: str | None = None,
    latency_ms: float | None = None,
    confidence: float | None = None,
    observed_at: datetime | None = None,
) -> dict[str, Any]:
    """Fait domaine ``self`` observation seule (Atom-like), source=telemetry."""
    conf = (
        SELF_TRACES_DEFAULT_CONFIDENCE
        if confidence is None
        else max(0.0, min(1.0, float(confidence)))
    )
    now = observed_at or datetime.now(timezone.utc)
    args = [str(module or "unknown"), str(step or "step")]
    value = str(outcome_class) if outcome_class else None
    atom: dict[str, Any] = {
        "domain": "self",
        "pred": "trace",
        "args": args,
        "value": value,
        "confidence": conf,
        "source": "telemetry",
        "observed_at": now.isoformat(),
        "observation_only": True,
    }
    if latency_ms is not None:
        atom["latency_ms"] = float(latency_ms)
    return atom


def record_trace(
    user_id: str,
    step: str,
    *,
    latency_ms: float | None = None,
    outcome_class: str | None = None,
    module: str | None = None,
    summary: dict[str, Any] | None = None,
    confidence: float | None = None,
    observed_at: datetime | None = None,
    ttl_days: float | None = None,
) -> dict[str, Any]:
    """Enregistre une trace. No-op si ``SELF_IMPROVE_ENABLED=0``."""
    if not is_enabled():
        return {"ok": True, "recorded": False, "why": "self_improve_disabled"}

    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "recorded": False, "error": "user_id_required"}
    now = observed_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    days = SELF_TRACES_TTL_DAYS if ttl_days is None else float(ttl_days)
    ttl = now + timedelta(days=max(0.01, days))
    conf = (
        SELF_TRACES_DEFAULT_CONFIDENCE
        if confidence is None
        else max(0.0, min(1.0, float(confidence)))
    )
    clean = _sanitize_summary(summary)
    row = {
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "step": str(step or "unknown"),
        "latency_ms": None if latency_ms is None else float(latency_ms),
        "outcome_class": outcome_class,
        "module": module,
        "summary": clean,
        "source": "telemetry",
        "confidence": conf,
        "observed_at": now,
        "ttl_at": ttl,
        "atom": observation_atom(
            module=module or "unknown",
            step=step,
            outcome_class=outcome_class,
            latency_ms=latency_ms,
            confidence=conf,
            observed_at=now,
        ),
    }

    if _use_memory():
        _memory_append(row)
        return {"ok": True, "recorded": True, "store": "memory", "id": row["id"], "atom": row["atom"]}

    try:
        conn = _pg()
    except Exception as exc:
        import logging
        logging.getLogger("sindia.self_improve.telemetry").warning(
            "postgres unavailable, memory fallback: %s", type(exc).__name__
        )
        _memory_append(row)
        return {
            "ok": True,
            "recorded": True,
            "store": "memory",
            "id": row["id"],
            "atom": row["atom"],
            "error": "store_fallback_memory",
        }

    try:
        _ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO self_traces (
                id, user_id, step, latency_ms, outcome_class, module,
                summary, source, confidence, observed_at, ttl_at
            ) VALUES (
                %s::uuid, %s, %s, %s, %s, %s,
                %s::jsonb, %s, %s, %s, %s
            )
            """,
            (
                row["id"],
                uid,
                row["step"],
                row["latency_ms"],
                outcome_class,
                module,
                json.dumps(clean, ensure_ascii=False),
                "telemetry",
                conf,
                now,
                ttl,
            ),
        )
        conn.commit()
        return {"ok": True, "recorded": True, "store": "postgres", "id": row["id"], "atom": row["atom"]}
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        import logging
        logging.getLogger("sindia.self_improve.telemetry").warning(
            "insert failed, memory fallback: %s", type(exc).__name__
        )
        _memory_append(row)
        return {
            "ok": True,
            "recorded": True,
            "store": "memory",
            "id": row["id"],
            "atom": row["atom"],
            "error": "store_fallback_memory",
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


def list_traces(
    user_id: str,
    *,
    limit: int = 100,
    module: str | None = None,
) -> list[dict[str, Any]]:
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return []
    lim = max(1, min(500, int(limit)))
    # Préférer Postgres quand disponible — ne pas court-circuiter si mémoire non vide
    if _backend == "memory" or _use_memory():
        with _LOCK:
            rows = [r for r in _memory if r.get("user_id") == uid]
        if module:
            rows = [r for r in rows if r.get("module") == module]
        rows = sorted(rows, key=lambda r: r.get("observed_at") or datetime.min, reverse=True)
        return rows[:lim]

    try:
        conn = _pg()
    except Exception:
        with _LOCK:
            rows = [r for r in _memory if r.get("user_id") == uid]
        return rows[:lim]

    try:
        _ensure_schema(conn)
        if module:
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, step, latency_ms, outcome_class,
                       module, summary, source, confidence, observed_at, ttl_at
                FROM self_traces
                WHERE user_id = %s AND module = %s AND ttl_at > NOW()
                ORDER BY observed_at DESC LIMIT %s
                """,
                (uid, module, lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, step, latency_ms, outcome_class,
                       module, summary, source, confidence, observed_at, ttl_at
                FROM self_traces
                WHERE user_id = %s AND ttl_at > NOW()
                ORDER BY observed_at DESC LIMIT %s
                """,
                (uid, lim),
            ).fetchall()
        return [dict(r) for r in (rows or [])]
    except Exception:
        with _LOCK:
            return [r for r in _memory if r.get("user_id") == uid][:lim]
    finally:
        try:
            conn.close()
        except Exception:
            pass


def purge_expired(*, now: datetime | None = None) -> dict[str, Any]:
    """Supprime les traces dont ``ttl_at`` est dépassé."""
    if not is_enabled():
        return {"ok": True, "purged": 0, "why": "self_improve_disabled"}
    t = now or datetime.now(timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    purged_mem = 0
    with _LOCK:
        keep: list[dict[str, Any]] = []
        for row in _memory:
            ttl = row.get("ttl_at")
            if isinstance(ttl, datetime) and ttl <= t:
                purged_mem += 1
            else:
                keep.append(row)
        _memory[:] = keep

    purged_pg = 0
    if not _use_memory():
        try:
            conn = _pg()
        except Exception:
            conn = None
        if conn is not None:
            try:
                _ensure_schema(conn)
                cur = conn.execute(
                    "DELETE FROM self_traces WHERE ttl_at <= %s",
                    (t,),
                )
                purged_pg = int(cur.rowcount or 0)
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    return {"ok": True, "purged": purged_mem + purged_pg, "memory": purged_mem, "postgres": purged_pg}


@contextmanager
def instrument_step(
    user_id: str,
    step: str,
    *,
    module: str | None = None,
    summary: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Context manager de mesure : latence + record_trace à la sortie."""
    state: dict[str, Any] = {
        "outcome_class": None,
        "summary": dict(summary or {}),
        "module": module,
        "recorded": None,
    }
    t0 = time.perf_counter()
    try:
        yield state
    except Exception as exc:
        state["outcome_class"] = state.get("outcome_class") or "exception"
        state["summary"] = {**state.get("summary", {}), "error_type": type(exc).__name__}
        raise
    finally:
        latency_ms = (time.perf_counter() - t0) * 1000.0
        state["latency_ms"] = round(latency_ms, 3)
        state["recorded"] = record_trace(
            user_id,
            step,
            latency_ms=latency_ms,
            outcome_class=state.get("outcome_class"),
            module=state.get("module") or module,
            summary=state.get("summary"),
        )


def record_compare_outcome(
    user_id: str,
    comparison: dict[str, Any] | None,
    *,
    module: str = "compare_outcome",
    action: str | None = None,
    latency_ms: float | None = None,
) -> dict[str, Any]:
    """Point d'accroche depuis ``compare`` / exécuteurs."""
    refresh()
    if not is_enabled():
        return {"ok": True, "recorded": False, "why": "self_improve_disabled"}
    comp = comparison or {}
    summary = {
        "action": action,
        "surprise_bits": comp.get("surprise_bits"),
        "n_confirmed": comp.get("n_confirmed"),
        "n_contradicted": comp.get("n_contradicted"),
        "side_effects": comp.get("side_effects"),
        "basis": comp.get("basis"),
    }
    return record_trace(
        user_id,
        "compare_outcome",
        latency_ms=latency_ms,
        outcome_class=str(comp.get("class") or "") or None,
        module=module,
        summary={k: v for k, v in summary.items() if v is not None},
    )
