"""P1 — Perception → s_t continue.

Après chaque tick perception réussi : reconstruit DigitalState (projecteurs),
met à jour un cache processus, et optionnellement persiste un snapshot
d'audit (TTL). Kill switches : DIGITAL_STATE_CONTINUOUS, DIGITAL_STATE_SNAPSHOTS.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from core.identity import DEFAULT_USER_ID
from world.digital_state import (
    SCHEMA_VERSION,
    build_digital_state,
    digital_state_enabled,
    slot_vector,
)

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

DIGITAL_STATE_CONTINUOUS = os.getenv(
    "DIGITAL_STATE_CONTINUOUS", "1"
).strip().lower() not in ("", "0", "false", "no", "off")

DIGITAL_STATE_SNAPSHOTS = os.getenv(
    "DIGITAL_STATE_SNAPSHOTS", "0"
).strip().lower() not in ("", "0", "false", "no", "off")

SNAPSHOT_TTL_H = int(os.getenv("DIGITAL_STATE_SNAPSHOT_TTL_H", "48"))

# Cache processus : dernier s_t par user (lecture continue hors GET).
_cache: dict[str, dict[str, Any]] = {}


def continuous_enabled() -> bool:
    return bool(DIGITAL_STATE_CONTINUOUS and digital_state_enabled())


def snapshots_enabled() -> bool:
    return bool(DIGITAL_STATE_SNAPSHOTS and continuous_enabled())


def get_cached_state(user_id: str | None = None) -> dict[str, Any] | None:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _cache.get(uid)
    return dict(st) if st else None


def clear_cache(user_id: str | None = None) -> None:
    if user_id is None:
        _cache.clear()
        return
    _cache.pop((user_id or DEFAULT_USER).strip() or DEFAULT_USER, None)


def delta_slots(
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Diff déterministe des valeurs de slots (id, from, to)."""
    if not after:
        return []
    a_slots = (after or {}).get("slots") or {}
    b_slots = (before or {}).get("slots") or {}
    out: list[dict[str, Any]] = []
    for sid in after.get("slot_order") or sorted(a_slots.keys()):
        av = (a_slots.get(sid) or {}).get("value")
        bv = (b_slots.get(sid) or {}).get("value")
        if av != bv:
            out.append({"id": sid, "from": bv, "to": av})
    return out


def refresh_user(
    user_id: str | None = None,
    *,
    legacy: dict[str, Any] | None = None,
    now: datetime | None = None,
    source: str = "perception:tick",
    persist: bool | None = None,
    builder: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Reconstruit s_t, met à jour le cache, snapshot optionnel.

    `builder` injectable pour tests (défaut : build_digital_state).
    """
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not continuous_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "DIGITAL_STATE_CONTINUOUS off ou DIGITAL_STATE_V1 off",
            "user_id": uid,
        }

    build = builder or build_digital_state
    prev = _cache.get(uid)
    state = build(uid, legacy=legacy, now=now)
    state = dict(state)
    state["continuous"] = True
    state["source"] = source
    _cache[uid] = state

    changed = delta_slots(prev, state)
    snap_res: dict[str, Any] | None = None
    do_persist = DIGITAL_STATE_SNAPSHOTS if persist is None else bool(persist)
    if do_persist:
        snap_res = persist_snapshot(state, source=source)

    _passive_observe_slots(uid, state, now=now, source=source)

    return {
        "ok": True,
        "skipped": False,
        "user_id": uid,
        "t": state.get("t"),
        "n_changed": len(changed),
        "changed": changed[:32],
        "summary": state.get("summary"),
        "snapshot": snap_res,
    }


def _passive_observe_slots(
    user_id: str,
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    source: str = "perception:tick",
) -> None:
    """Dérive passive sur les slots numériques. Jamais bloquant."""
    try:
        from world import passive_transitions as pt

        slots = state.get("slots") or {}
        atoms: list[dict[str, Any]] = []
        for sid, slot in slots.items():
            if not isinstance(slot, dict):
                continue
            atoms.append(
                {
                    "domain": "digital",
                    "pred": "slot",
                    "args": [str(sid)],
                    "value": slot.get("value"),
                }
            )
        ts = None
        if now is not None:
            ts = now.timestamp() if hasattr(now, "timestamp") else float(now)
        pt.observe(user_id, atoms, source=f"digital:{source}", now=ts)
    except Exception:
        return


def users_from_tick_rapport(rapport: list[dict] | None) -> list[str]:
    """Users dont au moins un job a réellement tourné (déterministe, unique)."""
    seen: set[str] = set()
    ordered: list[str] = []
    for row in rapport or []:
        if not row.get("run"):
            continue
        if row.get("ok") is False:
            continue
        uid = str(row.get("user_id") or "").strip()
        if not uid:
            # tick rapport historique : user_id peut être absent → défaut
            uid = DEFAULT_USER
        if uid not in seen:
            seen.add(uid)
            ordered.append(uid)
    return ordered


def after_perception_tick(
    rapport: list[dict] | None,
    *,
    source: str = "perception:tick",
    now: datetime | None = None,
    persist: bool | None = None,
    builder: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Hook post-tick : refresh s_t pour chaque user touché."""
    if not continuous_enabled():
        return {"ok": True, "skipped": True, "refreshed": []}

    users = users_from_tick_rapport(rapport)
    if not users:
        # Aucun job run → pas de refresh (évite spam snapshots)
        return {"ok": True, "skipped": False, "refreshed": [], "n_users": 0}

    refreshed: list[dict[str, Any]] = []
    for uid in users:
        refreshed.append(
            refresh_user(
                uid,
                now=now,
                source=source,
                persist=persist,
                builder=builder,
            )
        )

    purged = 0
    if snapshots_enabled() if persist is None else bool(persist):
        purged = purge_snapshots(ttl_h=SNAPSHOT_TTL_H)

    # P3 — dynamique événementielle sur s_t (défensif)
    events_out: dict[str, Any] | None = None
    try:
        from world.event_rules import after_state_refresh

        events_out = after_state_refresh(
            {"ok": True, "refreshed": refreshed, "skipped": False}
        )
    except Exception as exc:
        events_out = {"ok": False, "error": str(exc)}

    # Learn transitions depuis delta_slots (sans bypass graphe / DigitalState)
    learn_out: list[dict[str, Any]] = []
    try:
        from causality.learn import observation_transitions

        for row in refreshed:
            if row.get("skipped"):
                continue
            uid = str(row.get("user_id") or "").strip()
            changed = list(row.get("changed") or [])
            if not uid or not changed:
                continue
            learn_out.append(observation_transitions(uid, changed, now=now))
    except Exception as exc:
        learn_out.append({"ok": False, "error": str(exc)})

    return {
        "ok": True,
        "skipped": False,
        "n_users": len(users),
        "refreshed": refreshed,
        "purged_snapshots": purged,
        "event_rules": events_out,
        "learn_transitions": learn_out,
    }


def persist_snapshot(
    state: dict[str, Any],
    *,
    source: str = "perception:tick",
    conn=None,
) -> dict[str, Any]:
    """Écrit un snapshot d'audit (best-effort). Pas d'exception vers l'appelant."""
    if not state:
        return {"ok": False, "error": "state vide"}
    uid = str(state.get("user_id") or DEFAULT_USER)
    t_raw = state.get("t")
    try:
        if isinstance(t_raw, datetime):
            t_dt = t_raw
        else:
            t_dt = datetime.fromisoformat(str(t_raw).replace("Z", "+00:00"))
    except Exception:
        t_dt = datetime.now(timezone.utc)

    payload = {
        "user_id": uid,
        "schema_version": int(state.get("schema_version") or SCHEMA_VERSION),
        "t": t_dt,
        "summary": state.get("summary") or {},
        "slot_vector": slot_vector(state),
        "state": state,
        "source": source,
    }

    own_conn = conn is None
    try:
        if conn is None:
            from db import get_connection

            conn = get_connection()
        conn.execute(
            """
            INSERT INTO digital_state_snapshots
                (user_id, schema_version, t, summary, slot_vector, state, source)
            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
            """,
            (
                payload["user_id"],
                payload["schema_version"],
                payload["t"],
                json.dumps(payload["summary"]),
                json.dumps(payload["slot_vector"]),
                json.dumps(payload["state"], default=str),
                payload["source"],
            ),
        )
        if own_conn:
            conn.commit()
        return {"ok": True, "persisted": True, "user_id": uid}
    except Exception as exc:
        return {"ok": False, "persisted": False, "error": str(exc)}
    finally:
        if own_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def purge_snapshots(
    *,
    ttl_h: int | None = None,
    now: datetime | None = None,
    conn=None,
) -> int:
    """Supprime les snapshots plus vieux que TTL heures. Retourne nb effacés."""
    hours = int(ttl_h if ttl_h is not None else SNAPSHOT_TTL_H)
    if hours <= 0:
        return 0
    t_now = now or datetime.now(timezone.utc)
    cutoff = t_now - timedelta(hours=hours)
    own_conn = conn is None
    try:
        if conn is None:
            from db import get_connection

            conn = get_connection()
        cur = conn.execute(
            """
            DELETE FROM digital_state_snapshots
            WHERE created_at < %s
            RETURNING id
            """,
            (cutoff,),
        )
        rows = cur.fetchall() if cur is not None else []
        if own_conn:
            conn.commit()
        return len(rows or [])
    except Exception:
        return 0
    finally:
        if own_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def list_snapshots(
    user_id: str | None = None,
    *,
    limit: int = 20,
    conn=None,
) -> dict[str, Any]:
    """Liste récente des snapshots (métadonnées, sans state complet)."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    own_conn = conn is None
    try:
        if conn is None:
            from db import get_connection

            conn = get_connection()
        rows = conn.execute(
            """
            SELECT id::text AS id, user_id, schema_version, t, summary, source, created_at
            FROM digital_state_snapshots
            WHERE user_id = %s
            ORDER BY t DESC
            LIMIT %s
            """,
            (uid, int(limit)),
        ).fetchall()
        out = []
        for r in rows or []:
            d = dict(r)
            for k in ("t", "created_at"):
                if d.get(k) is not None and hasattr(d[k], "isoformat"):
                    d[k] = d[k].isoformat()
            out.append(d)
        return {"ok": True, "user_id": uid, "data": out}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "data": []}
    finally:
        if own_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass
