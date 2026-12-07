"""Apprentissage de seuils (stump) + persistance des essais / paramètres.

Après une comparaison ``confirmed`` / ``partial`` / ``contradicted``, on
enregistre la valeur du slot *avant* l'action. Un stump déterministe
propose un seuil si les minimums sont atteints ; la proposition passe
par la popup HITL (``ajuster_seuil``). Rien n'est écrit sans Approuver.

Tables : ``monde_action_trials``, ``monde_action_params`` (migration 0033).
Repli mémoire si Postgres est absent ou si la file HITL est en mode
mémoire. Demi-vie 30 jours, comme ``action_stats``.
"""

from __future__ import annotations

import threading
from typing import Any

from world.action_stats import HALF_LIFE_S, decay_factor, now_ts

MIN_TRIALS = 10
MIN_PER_CLASS = 3
MIN_PER_SIDE = 4
MIN_GAP = 0.4
REJECT_COOLDOWN_S = 14 * 24 * 3600.0

_ENSURE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS monde_action_trials (
        user_id TEXT NOT NULL,
        action TEXT NOT NULL,
        tunable_key TEXT NOT NULL,
        slot TEXT NOT NULL,
        value DOUBLE PRECISION NOT NULL,
        ok BOOLEAN NOT NULL,
        at DOUBLE PRECISION NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS monde_action_params (
        user_id TEXT NOT NULL,
        action TEXT NOT NULL,
        tunable_key TEXT NOT NULL,
        slot TEXT NOT NULL,
        cmp TEXT NOT NULL,
        value DOUBLE PRECISION NOT NULL,
        high DOUBLE PRECISION,
        status TEXT NOT NULL
            CHECK (status IN ('active', 'rejected')),
        source_proposal_id TEXT,
        since DOUBLE PRECISION NOT NULL,
        PRIMARY KEY (user_id, action, tunable_key)
    )
    """,
)

_LOCK = threading.Lock()
_trials: list[dict[str, Any]] = []
_params: dict[tuple[str, str, str], dict[str, Any]] = {}
# Refus d'une proposition alors qu'une autre valeur est déjà active (PK unique).
_rejects: list[dict[str, Any]] = []
_backend = "auto"
_schema_ready = False


def set_backend(mode: str) -> None:
    global _backend, _schema_ready
    if mode not in {"auto", "memory"}:
        raise ValueError("backend ∈ {auto, memory}")
    _backend = mode
    _schema_ready = False


def backend() -> str:
    return _backend


def _use_memory() -> bool:
    if _backend == "memory":
        return True
    try:
        from world.monde_hitl import queue_backend

        return queue_backend() == "memory"
    except Exception:
        return False


def clear_memory() -> None:
    with _LOCK:
        _trials.clear()
        _params.clear()
        _rejects.clear()


def clear_user(user_id: str) -> None:
    uid = _uid(user_id)
    with _LOCK:
        _trials[:] = [t for t in _trials if t["user_id"] != uid]
        _rejects[:] = [r for r in _rejects if r["user_id"] != uid]
        for key in [k for k in _params if k[0] == uid]:
            _params.pop(key, None)
    if _use_memory():
        return
    try:
        conn = _pg_conn()
    except Exception:
        return
    try:
        conn.execute("DELETE FROM monde_action_trials WHERE user_id = %s", (uid,))
        conn.execute("DELETE FROM monde_action_params WHERE user_id = %s", (uid,))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        conn.close()


def _uid(user_id: str | None) -> str:
    return (user_id or "").strip() or "default"


def _pg_conn():
    global _schema_ready
    from db import get_connection

    conn = get_connection()
    if not _schema_ready:
        for stmt in _ENSURE_SQL:
            conn.execute(stmt)
        conn.commit()
        _schema_ready = True
    return conn


# --------------------------------------------------------------------------
# Essais
# --------------------------------------------------------------------------

def record_trial(
    user_id: str,
    action: str,
    tunable_key: str,
    slot: str,
    value: float,
    ok: bool,
    *,
    now: float | None = None,
    server_side: bool = False,
) -> dict[str, Any]:
    """Enregistre un essai. Seuls les essais ``server_side=True`` comptent (#47)."""
    if not server_side:
        return {
            "ok": False,
            "error": "server_trials_only",
            "ignored": True,
        }
    uid = _uid(user_id)
    row = {
        "user_id": uid,
        "action": action,
        "tunable_key": tunable_key,
        "slot": slot,
        "value": float(value),
        "ok": bool(ok),
        "at": now_ts(now),
    }
    store = _save_trial(row)
    return {"ok": True, "store": store, "trial": row}


def _save_trial(row: dict[str, Any]) -> str:
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                conn.execute(
                    "INSERT INTO monde_action_trials "
                    "(user_id, action, tunable_key, slot, value, ok, at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        row["user_id"],
                        row["action"],
                        row["tunable_key"],
                        row["slot"],
                        row["value"],
                        row["ok"],
                        row["at"],
                    ),
                )
                conn.commit()
                return "postgres"
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    with _LOCK:
        _trials.append(dict(row))
    return "memory"


def list_trials(
    user_id: str,
    action: str | None = None,
    tunable_key: str | None = None,
) -> list[dict[str, Any]]:
    uid = _uid(user_id)
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                sql = (
                    "SELECT user_id, action, tunable_key, slot, value, ok, at "
                    "FROM monde_action_trials WHERE user_id = %s"
                )
                args: list[Any] = [uid]
                if action is not None:
                    sql += " AND action = %s"
                    args.append(action)
                if tunable_key is not None:
                    sql += " AND tunable_key = %s"
                    args.append(tunable_key)
                sql += " ORDER BY at"
                rows = conn.execute(sql, tuple(args)).fetchall()
                return [dict(r) for r in rows or []]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    with _LOCK:
        out = [dict(t) for t in _trials if t["user_id"] == uid]
    if action is not None:
        out = [t for t in out if t["action"] == action]
    if tunable_key is not None:
        out = [t for t in out if t["tunable_key"] == tunable_key]
    out.sort(key=lambda t: float(t["at"]))
    return out


def trials_summary(
    user_id: str,
    action: str,
    tunable_key: str,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    t = now_ts(now)
    rows = list_trials(user_id, action, tunable_key)
    n = 0.0
    k_ok = 0.0
    for row in rows:
        w = decay_factor(float(row["at"]), t)
        n += w
        if row["ok"]:
            k_ok += w
    return {
        "n_trials": round(n, 3),
        "k_ok": round(k_ok, 3),
        "raw": len(rows),
    }


# --------------------------------------------------------------------------
# Paramètres (actifs / refusés)
# --------------------------------------------------------------------------

def list_params(user_id: str | None, action: str | None = None) -> list[dict[str, Any]]:
    uid = _uid(user_id)
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                sql = (
                    "SELECT user_id, action, tunable_key, slot, cmp, value, high, "
                    "status, source_proposal_id, since "
                    "FROM monde_action_params WHERE user_id = %s"
                )
                args: list[Any] = [uid]
                if action is not None:
                    sql += " AND action = %s"
                    args.append(action)
                rows = conn.execute(sql, tuple(args)).fetchall()
                return [_param_row(dict(r)) for r in rows or []]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    with _LOCK:
        rows = [dict(v) for k, v in _params.items() if k[0] == uid]
    if action is not None:
        rows = [r for r in rows if r["action"] == action]
    return rows


def get_active_param(user_id: str, action: str, tunable_key: str) -> dict[str, Any] | None:
    for row in list_params(user_id, action):
        if row["tunable_key"] == tunable_key and row["status"] == "active":
            return row
    return None


def _param_row(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": str(raw["user_id"]),
        "action": str(raw["action"]),
        "tunable_key": str(raw["tunable_key"]),
        "slot": str(raw["slot"]),
        "cmp": str(raw["cmp"]),
        "value": float(raw["value"]),
        "high": None if raw.get("high") is None else float(raw["high"]),
        "status": str(raw["status"]),
        "source_proposal_id": raw.get("source_proposal_id"),
        "since": float(raw.get("since") or 0.0),
    }


def clamp_threshold(
    value: float,
    *,
    min_value: float,
    max_value: float,
    current: float | None = None,
    max_step: float | None = None,
) -> float:
    """Borne un seuil : [min, max] et pas maximal par mise à jour (#47)."""
    v = float(value)
    lo = float(min_value)
    hi = float(max_value)
    if lo > hi:
        lo, hi = hi, lo
    v = min(hi, max(lo, v))
    if current is not None and max_step is not None and float(max_step) >= 0:
        cur = float(current)
        step = float(max_step)
        v = min(cur + step, max(cur - step, v))
        v = min(hi, max(lo, v))
    return v


def write_param(
    user_id: str,
    action: str,
    tunable_key: str,
    *,
    slot: str,
    cmp: str,
    value: float,
    status: str,
    high: float | None = None,
    source_proposal_id: str | None = None,
    now: float | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    max_step: float | None = None,
    current: float | None = None,
) -> dict[str, Any]:
    if status not in {"active", "rejected"}:
        raise ValueError("status ∈ {active, rejected}")
    uid = _uid(user_id)
    bounded = float(value)
    if min_value is not None and max_value is not None:
        bounded = clamp_threshold(
            bounded,
            min_value=min_value,
            max_value=max_value,
            current=current,
            max_step=max_step,
        )
    row = {
        "user_id": uid,
        "action": action,
        "tunable_key": tunable_key,
        "slot": slot,
        "cmp": cmp,
        "value": bounded,
        "high": None if high is None else float(high),
        "status": status,
        "source_proposal_id": source_proposal_id,
        "since": now_ts(now),
    }
    store = _save_param(row)
    return {"ok": True, "store": store, "param": row}


def activate_param(
    user_id: str,
    action: str,
    tunable_key: str,
    *,
    slot: str,
    cmp: str,
    value: float,
    source_proposal_id: str | None = None,
    now: float | None = None,
    min_value: float | None = None,
    max_value: float | None = None,
    max_step: float | None = None,
    current: float | None = None,
) -> dict[str, Any]:
    # Bornes depuis le catalogue si non fournies
    if min_value is None or max_value is None or max_step is None:
        try:
            from world.action_models import get_model

            model = get_model(action)
            if model is not None:
                for tun in model.tunables:
                    if tun.key == tunable_key:
                        if min_value is None:
                            min_value = tun.min_value
                        if max_value is None:
                            max_value = tun.max_value
                        if max_step is None:
                            max_step = tun.max_step
                        break
        except Exception:
            pass
    if current is None:
        active = get_active_param(user_id, action, tunable_key)
        if active is not None:
            current = float(active["value"])
    return write_param(
        user_id,
        action,
        tunable_key,
        slot=slot,
        cmp=cmp,
        value=value,
        status="active",
        source_proposal_id=source_proposal_id,
        now=now,
        min_value=min_value,
        max_value=max_value,
        max_step=max_step,
        current=current,
    )


def reject_param(
    user_id: str,
    action: str,
    tunable_key: str,
    *,
    slot: str,
    cmp: str,
    value: float,
    source_proposal_id: str | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Enregistre un refus. Ne touche jamais une valeur ``active`` distincte."""
    uid = _uid(user_id)
    active = get_active_param(uid, action, tunable_key)
    if active is not None and abs(float(active["value"]) - float(value)) > 1e-9:
        return _remember_reject_aside(
            uid,
            action,
            tunable_key,
            slot=slot,
            cmp=cmp,
            value=value,
            source_proposal_id=source_proposal_id,
            now=now,
        )
    return write_param(
        uid,
        action,
        tunable_key,
        slot=slot,
        cmp=cmp,
        value=value,
        status="rejected",
        source_proposal_id=source_proposal_id,
        now=now,
    )


def _remember_reject_aside(
    uid: str,
    action: str,
    tunable_key: str,
    *,
    slot: str,
    cmp: str,
    value: float,
    source_proposal_id: str | None,
    now: float | None,
) -> dict[str, Any]:
    """Refus à côté d'une valeur active (même PK) : cooldown sans écraser l'active."""
    row = {
        "user_id": uid,
        "action": action,
        "tunable_key": tunable_key,
        "slot": slot,
        "cmp": cmp,
        "value": float(value),
        "high": None,
        "status": "rejected",
        "source_proposal_id": source_proposal_id,
        "since": now_ts(now),
    }
    with _LOCK:
        _rejects.append(dict(row))
    return {"ok": True, "store": "memory", "param": row, "kept_active": True}


def _save_param(row: dict[str, Any]) -> str:
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                conn.execute(
                    "INSERT INTO monde_action_params "
                    "(user_id, action, tunable_key, slot, cmp, value, high, status, "
                    "source_proposal_id, since) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (user_id, action, tunable_key) DO UPDATE SET "
                    "slot = EXCLUDED.slot, cmp = EXCLUDED.cmp, value = EXCLUDED.value, "
                    "high = EXCLUDED.high, status = EXCLUDED.status, "
                    "source_proposal_id = EXCLUDED.source_proposal_id, "
                    "since = EXCLUDED.since",
                    (
                        row["user_id"],
                        row["action"],
                        row["tunable_key"],
                        row["slot"],
                        row["cmp"],
                        row["value"],
                        row["high"],
                        row["status"],
                        row["source_proposal_id"],
                        row["since"],
                    ),
                )
                conn.commit()
                return "postgres"
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    key = (row["user_id"], row["action"], row["tunable_key"])
    with _LOCK:
        _params[key] = dict(row)
    return "memory"


def read_param_value(user_id: str, action: str, tunable_key: str) -> float | None:
    row = get_active_param(user_id, action, tunable_key)
    return None if row is None else float(row["value"])


# --------------------------------------------------------------------------
# Stump déterministe
# --------------------------------------------------------------------------

def _side(value: float, threshold: float, cmp: str) -> bool:
    """Vrai si ``value`` satisfait la précondition ``cmp threshold``."""
    if cmp == "lt":
        return value < threshold
    if cmp == "le":
        return value <= threshold
    if cmp == "gt":
        return value > threshold
    if cmp == "ge":
        return value >= threshold
    return value == threshold


def _round_threshold(value: float, unit_fr: str) -> float:
    if unit_fr == "%" or abs(value) >= 10:
        return round(value, 1) if not float(value).is_integer() else float(int(round(value)))
    rounded = round(value, 2)
    if float(rounded).is_integer():
        return float(int(rounded))
    return rounded


def find_threshold(
    trials: list[dict[str, Any]],
    cmp: str,
    *,
    min_value: float,
    max_value: float,
    unit_fr: str = "",
    current: float | None = None,
    max_step: float | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Stump à un seuil. Identique à chaque appel (pas d'aléa). Borné (#47)."""
    t = now_ts(now)
    weighted: list[tuple[float, float, bool]] = []
    for row in trials:
        w = decay_factor(float(row["at"]), t)
        if w <= 0:
            continue
        weighted.append((float(row["value"]), w, bool(row["ok"])))
    n_total = sum(w for _, w, _ in weighted)
    if n_total < MIN_TRIALS - 1e-9:
        return None
    n_ok = sum(w for _, w, ok in weighted if ok)
    n_fail = n_total - n_ok
    if n_ok < MIN_PER_CLASS - 1e-9 or n_fail < MIN_PER_CLASS - 1e-9:
        return None

    values = sorted({v for v, _, _ in weighted})
    if len(values) < 2:
        return None
    candidates = [(values[i] + values[i + 1]) / 2.0 for i in range(len(values) - 1)]

    best: dict[str, Any] | None = None
    for raw in candidates:
        thr = clamp_threshold(
            _round_threshold(raw, unit_fr),
            min_value=min_value,
            max_value=max_value,
            current=current,
            max_step=max_step,
        )
        if thr < min_value or thr > max_value:
            continue
        side_w = other_w = side_ok = other_ok = 0.0
        for value, w, ok in weighted:
            if _side(value, thr, cmp):
                side_w += w
                if ok:
                    side_ok += w
            else:
                other_w += w
                if ok:
                    other_ok += w
        if side_w < MIN_PER_SIDE - 1e-9 or other_w < MIN_PER_SIDE - 1e-9:
            continue
        rate_side = side_ok / side_w
        rate_other = other_ok / other_w
        gap = rate_side - rate_other
        if gap < MIN_GAP - 1e-12:
            continue
        cand = {
            "value": thr,
            "gap": gap,
            "n_ok_side": round(side_w, 6),
            "k_ok_side": round(side_ok, 6),
            "n_other": round(other_w, 6),
            "k_other": round(other_ok, 6),
            "n_trials": round(n_total, 6),
            "rate_side": rate_side,
            "rate_other": rate_other,
        }
        if best is None or _better(cand, best, current):
            best = cand
    return best


def _better(cand: dict[str, Any], best: dict[str, Any], current: float | None) -> bool:
    if cand["gap"] > best["gap"] + 1e-12:
        return True
    if abs(cand["gap"] - best["gap"]) > 1e-12:
        return False
    if current is not None:
        d_c = abs(cand["value"] - current)
        d_b = abs(best["value"] - current)
        if d_c < d_b - 1e-12:
            return True
        if d_c > d_b + 1e-12:
            return False
    return cand["value"] < best["value"]


# --------------------------------------------------------------------------
# Proposition HITL
# --------------------------------------------------------------------------

def _before_slot(prediction: dict | None, slot: str) -> float | None:
    """Legacy : lit une prédiction client. Préférer ``_live_slot_value``."""
    for row in (prediction or {}).get("before") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("pred") or "") != "slot":
            continue
        args = row.get("args") or []
        if not args or str(args[0]) != slot:
            continue
        if not row.get("present"):
            return None
        try:
            return float(str(row.get("value")).replace(",", "."))
        except (TypeError, ValueError):
            return None
    return None


def _live_slot_value(user_id: str, slot: str) -> float | None:
    """Valeur d'essai depuis ``assemble_live`` — ignore digital/graph client."""
    try:
        from world.monde import assemble_live

        monde = assemble_live(user_id)
    except Exception:
        return None
    digital = getattr(monde, "digital", None) or {}
    slots = digital.get("slots") if isinstance(digital, dict) else None
    if isinstance(slots, dict):
        row = slots.get(slot)
        if isinstance(row, dict) and row.get("value") is not None:
            try:
                return float(str(row["value"]).replace(",", "."))
            except (TypeError, ValueError):
                pass
    for atom in getattr(monde, "atoms", ()) or ():
        if (
            getattr(atom, "domain", None) == "digital"
            and getattr(atom, "pred", None) == "slot"
            and getattr(atom, "args", None) == (slot,)
            and getattr(atom, "value", None) is not None
        ):
            try:
                return float(str(atom.value).replace(",", "."))
            except (TypeError, ValueError):
                return None
    return None


def _trial_slot_value(user_id: str, slot: str, prediction: dict | None = None) -> float | None:
    """Source de vérité : assemble_live. Ne pas faire confiance au client."""
    live = _live_slot_value(user_id, slot)
    if live is not None:
        return live
    # Fail-closed : ignorer prediction client (digital/graph spoofable).
    _ = prediction
    return None


def _pending_same(
    user_id: str,
    action: str,
    tunable_key: str,
    value: float,
    cmp: str,
) -> bool:
    try:
        from world.monde_hitl import list_proposals

        rows = list_proposals(user_id, statut="pending").get("data") or []
    except Exception:
        return False
    for prop in rows:
        if str(prop.get("name") or "") != "ajuster_seuil":
            continue
        detail = ((prop.get("execution") or {}).get("threshold") or {})
        if (
            str(detail.get("action") or "") == action
            and str(detail.get("tunable_key") or "") == tunable_key
            and str(detail.get("cmp") or "") == cmp
        ):
            try:
                if abs(float(detail.get("new")) - float(value)) < 1e-9:
                    return True
            except (TypeError, ValueError):
                pass
        for atom in prop.get("add") or []:
            args = atom.get("args") or []
            if (
                str(atom.get("pred") or "") == "threshold"
                and len(args) >= 2
                and str(args[0]) == action
                and str(args[1]) == tunable_key
            ):
                try:
                    if abs(float(atom.get("value")) - float(value)) < 1e-9:
                        return True
                except (TypeError, ValueError):
                    pass
    return False


def _rejected_recent(
    user_id: str,
    action: str,
    tunable_key: str,
    value: float,
    cmp: str,
    now: float,
) -> bool:
    rows = [r for r in list_params(user_id, action) if r["status"] == "rejected"]
    with _LOCK:
        rows = rows + [
            dict(r)
            for r in _rejects
            if r["user_id"] == _uid(user_id)
            and r["action"] == action
            and r["tunable_key"] == tunable_key
        ]
    for row in rows:
        if row["tunable_key"] != tunable_key:
            continue
        if str(row.get("cmp") or "") != cmp:
            continue
        try:
            if abs(float(row["value"]) - float(value)) > 1e-9:
                continue
        except (TypeError, ValueError):
            continue
        if now - float(row.get("since") or 0.0) < REJECT_COOLDOWN_S:
            return True
    return False


_proof: dict[str, Any] | None = None


def _set_proof(detail: dict[str, Any] | None) -> None:
    global _proof
    _proof = None if detail is None else dict(detail)


def take_proof() -> dict[str, Any] | None:
    """Preuve en cours pour ``preview`` d'``ajuster_seuil`` (un coup).

    Interne uniquement — ne jamais sérialiser sous la clé ``_proof`` (#47).
    """
    global _proof
    detail = _proof
    _proof = None
    return detail


def peek_proof() -> dict[str, Any] | None:
    """Lecture interne pour preview. Jamais exposée brute au client/LLM."""
    return None if _proof is None else dict(_proof)


def public_threshold_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    """Vue client-safe d'un détail de seuil (sans ``_proof`` ni champs internes)."""
    if not isinstance(detail, dict):
        return {}
    allowed = {
        "action",
        "tunable_key",
        "slot",
        "cmp",
        "old",
        "new",
        "n_ok_side",
        "k_ok_side",
        "n_other",
        "k_other",
        "n_trials",
        "unit_fr",
    }
    return {k: detail[k] for k in allowed if k in detail}


def maybe_propose_thresholds(
    user_id: str,
    action: str,
    *,
    outcome: dict[str, Any] | None = None,
    prediction: dict | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Enregistre l'essai puis, si le stump trouve un seuil, met en file UNE proposition."""
    if action == "ajuster_seuil":
        return {"ok": True, "skipped": "ajuster_seuil"}
    outcome = outcome or {}
    if not outcome.get("real"):
        return {"ok": True, "skipped": "modèle seulement"}
    klass = str((outcome.get("comparison") or {}).get("class") or "")
    if klass in {"unverifiable", "run_failed", ""}:
        return {"ok": True, "skipped": klass or "sans classe"}
    if klass not in {"confirmed", "partial", "contradicted"}:
        return {"ok": True, "skipped": klass}
    from world.action_models import get_model
    from world.monde import Action, Atom, assemble
    from world.monde_hitl import submit_action

    model = get_model(action)
    if model is None or not model.tunables:
        return {"ok": True, "skipped": "pas de tunable"}
    t = now_ts(now)
    ok = klass == "confirmed"
    recorded = 0
    for tunable in model.tunables:
        # Essais : assemble_live uniquement (ignorer digital/graph client).
        value = _trial_slot_value(user_id, tunable.slot, prediction)
        if value is None:
            continue
        record_trial(
            user_id,
            action,
            tunable.key,
            tunable.slot,
            value,
            ok,
            now=t,
            server_side=True,
        )
        recorded += 1

    proposed = None
    for tunable in model.tunables:
        trials = list_trials(user_id, action, tunable.key)
        active = get_active_param(user_id, action, tunable.key)
        current = float(active["value"]) if active else tunable.default
        found = find_threshold(
            trials,
            tunable.cmp,
            min_value=tunable.min_value,
            max_value=tunable.max_value,
            unit_fr=tunable.unit_fr,
            current=current,
            max_step=tunable.max_step,
            now=t,
        )
        if found is None:
            continue
        new_val = clamp_threshold(
            float(found["value"]),
            min_value=tunable.min_value,
            max_value=tunable.max_value,
            current=current,
            max_step=tunable.max_step,
        )
        if active is not None and abs(float(active["value"]) - new_val) < 1e-9:
            continue
        if _pending_same(user_id, action, tunable.key, new_val, tunable.cmp):
            continue
        if _rejected_recent(user_id, action, tunable.key, new_val, tunable.cmp, t):
            continue
        detail = {
            "action": action,
            "tunable_key": tunable.key,
            "slot": tunable.slot,
            "cmp": tunable.cmp,
            "old": None if active is None else float(active["value"]),
            "new": new_val,
            "n_ok_side": found["n_ok_side"],
            "k_ok_side": found["k_ok_side"],
            "n_other": found["n_other"],
            "k_other": found["k_other"],
            "n_trials": found["n_trials"],
            "unit_fr": tunable.unit_fr,
        }
        atom = Atom(
            "digital",
            "threshold",
            (action, tunable.key),
            _num(new_val),
            cmp=tunable.cmp,
        )
        prop_action = Action("ajuster_seuil", add=(atom,))
        # Preuve injectée pour que preview_for rédige les steps complets.
        _set_proof(detail)
        try:
            queued = submit_action(user_id, prop_action, assemble())
        finally:
            _set_proof(None)
        if queued.get("queued"):
            try:
                from world.monde_hitl import _fetch, _persist

                entry = _fetch(queued["proposal"]["id"])
                if entry is not None:
                    execution = dict(entry.get("execution") or {})
                    safe_detail = public_threshold_detail(detail)
                    execution["threshold"] = safe_detail
                    execution.pop("_proof", None)
                    payload = dict(execution.get("payload") or {})
                    payload.pop("_proof", None)
                    payload.update(
                        {
                            "action": action,
                            "tunable": tunable.key,
                            "tunable_key": tunable.key,
                            "slot": tunable.slot,
                            "cmp": tunable.cmp,
                            "old": safe_detail.get("old"),
                            "new": new_val,
                            "n_ok_side": safe_detail.get("n_ok_side"),
                            "k_ok_side": safe_detail.get("k_ok_side"),
                            "n_other": safe_detail.get("n_other"),
                            "k_other": safe_detail.get("k_other"),
                            "n_trials": safe_detail.get("n_trials"),
                            "unit_fr": tunable.unit_fr,
                        }
                    )
                    execution["payload"] = payload
                    entry["execution"] = execution
                    _persist(entry)
                    queued["proposal"] = {
                        **queued["proposal"],
                        "execution": execution,
                    }
            except Exception:
                pass
            proposed = queued
            break  # UNE seule proposition
    return {
        "ok": True,
        "recorded": recorded,
        "proposed": bool(proposed and proposed.get("queued")),
        "proposal": None if not proposed else proposed.get("proposal"),
    }


def _num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def models_overview(user_id: str, *, now: float | None = None) -> dict[str, Any]:
    """Catalogue + paramètres actifs/refusés + résumé d'essais (API)."""
    from world.action_models import CATALOG, cmp_symbol, slot_label_fr

    t = now_ts(now)
    uid = _uid(user_id)
    params = list_params(uid)
    by_key = {(p["action"], p["tunable_key"]): p for p in params}
    with _LOCK:
        asides = [dict(r) for r in _rejects if r["user_id"] == uid]
    models = []
    for name, model in sorted(CATALOG.items()):
        tunables = []
        for tun in model.tunables:
            stored = by_key.get((name, tun.key))
            active_row = stored if stored and stored["status"] == "active" else None
            rejected_row = stored if stored and stored["status"] == "rejected" else None
            aside = [
                r
                for r in asides
                if r["action"] == name and r["tunable_key"] == tun.key
            ]
            rejected_view = rejected_row or (aside[-1] if aside else None)
            summary = trials_summary(uid, name, tun.key, now=t)
            tunables.append(
                {
                    "key": tun.key,
                    "slot": tun.slot,
                    "slot_fr": slot_label_fr(tun.slot),
                    "cmp": tun.cmp,
                    "cmp_symbol": cmp_symbol(tun.cmp),
                    "default": tun.default,
                    "min_value": tun.min_value,
                    "max_value": tun.max_value,
                    "max_step": tun.max_step,
                    "unit_fr": tun.unit_fr,
                    "active": None
                    if active_row is None
                    else {
                        "value": active_row["value"],
                        "since": active_row["since"],
                        "source_proposal_id": active_row.get("source_proposal_id"),
                    },
                    "rejected": None
                    if rejected_view is None
                    else {
                        "value": rejected_view["value"],
                        "since": rejected_view["since"],
                    },
                    "trials": summary,
                }
            )
        models.append(
            {
                "name": name,
                "executor": model.executor,
                "prior": model.prior,
                "horizon_s": model.horizon_s,
                "tunables": tunables,
            }
        )
    return {"ok": True, "user_id": uid, "models": models, "count": len(models)}
