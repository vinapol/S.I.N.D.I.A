"""Transitions passives : comment le monde change sans action SINDIA.

Deux modèles déterministes, explicables, sans mesures brutes longues :

- **Transitions discrètes** : compteurs décroissants (demi-vie 30 j) par
  ``(domaine, prédicat, args, de, vers, tranche_dt)``. Une valeur stable
  compte ``v → v`` ; l'expiration TTL compte ``v → expiré``.
- **Dérive numérique** : taux / heure estimé en ligne (Welford + oubli) par
  slot, avec moyenne, ``m2`` (pour σ) et dernière valeur vue.

``observe`` / ``observe_expiry`` ne lèvent jamais : l'ingestion capteur et
le tick de perception ne doivent pas être bloqués. CPU/RAM/batterie/heure
sont des flux d'observation libres ici ; ce module ne crée jamais d'action,
d'effet ni de proposition HITL.

Persistance : tables ``monde_passive_transitions`` / ``monde_passive_drift``
(migration 0034), repli mémoire si Postgres absent ou file HITL en mémoire.
"""

from __future__ import annotations

import math
import threading
from typing import Any

from world.action_stats import HALF_LIFE_S, decay_factor, now_ts

VERSION = 1
MIN_N_EFF = 5.0
MIN_WRITE_GAP_S = 5.0
EXPIRE_VAL = "expiré"
TRANSITION_P_MIN = 0.15
DRIFT_SIGMA_K = 2.0
DRIFT_MIN_TOL = 0.5
P_PERSIST_LO, P_PERSIST_HI = 0.05, 1.0

# Tranches de Δt (secondes) → libellé stable.
_DT_BOUNDS: tuple[tuple[float, str], ...] = (
    (30.0, "le30s"),
    (5 * 60.0, "le5min"),
    (3600.0, "le1h"),
    (24 * 3600.0, "le1j"),
)

_ENSURE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS monde_passive_transitions (
        user_id TEXT NOT NULL,
        domain TEXT NOT NULL,
        pred TEXT NOT NULL,
        args_key TEXT NOT NULL,
        from_val TEXT NOT NULL,
        to_val TEXT NOT NULL,
        dt_bucket TEXT NOT NULL,
        n DOUBLE PRECISION NOT NULL DEFAULT 0,
        last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, domain, pred, args_key, from_val, to_val, dt_bucket)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS monde_passive_drift (
        user_id TEXT NOT NULL,
        slot TEXT NOT NULL,
        n DOUBLE PRECISION NOT NULL DEFAULT 0,
        mean_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
        m2 DOUBLE PRECISION NOT NULL DEFAULT 0,
        last_value DOUBLE PRECISION NOT NULL DEFAULT 0,
        last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, slot)
    )
    """,
)

_LOCK = threading.Lock()
# Transitions : (uid, domain, pred, args_key, from, to, bucket) → {n, last_at}
_transitions: dict[tuple[str, str, str, str, str, str, str], dict[str, float]] = {}
# Dérive : (uid, slot) → {n, mean_rate, m2, last_value, last_at}
_drift: dict[tuple[str, str], dict[str, float]] = {}
# Dernier état vu par flux : (uid, source) → {flux_key → {domain, pred, args, value, at, numeric?}}
_last_state: dict[tuple[str, str], dict[tuple[str, str, str], dict[str, Any]]] = {}
# Anti-bavardage : (uid, domain, pred, args_key) → dernier enregistrement
_last_write: dict[tuple[str, str, str, str], float] = {}

_backend = "auto"
_schema_ready = False


# --------------------------------------------------------------------------
# Horloge, bandes, tranches
# --------------------------------------------------------------------------

def dt_bucket(dt_s: float) -> str:
    dt = max(0.0, float(dt_s))
    for bound, name in _DT_BOUNDS:
        if dt <= bound:
            return name
    return "gt1j"


def args_key(args: Any) -> str:
    if args is None:
        return ""
    if isinstance(args, (list, tuple)):
        return ":".join(str(a) for a in args)
    return str(args)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def band_value(v: Any) -> str:
    """Valeur catégorielle ; les nombres passent en bandes grossières (pas de 10)."""
    n = _num(v)
    if n is None:
        return "" if v is None else str(v)
    if abs(n) >= 1000:
        # Ordre de grandeur pour les grands compteurs.
        mag = 10 ** max(0, int(math.floor(math.log10(abs(n)))))
        lo = math.floor(n / mag) * mag
        return f"{int(lo)}-{int(lo + mag)}"
    lo = math.floor(n / 10.0) * 10.0
    return f"{int(lo)}-{int(lo + 10)}"


def _uid(user_id: str | None) -> str:
    return (user_id or "").strip() or "default"


def _flux_key(domain: str, pred: str, args: Any) -> tuple[str, str, str]:
    return (str(domain or ""), str(pred or ""), args_key(args))


def _slot_id(domain: str, pred: str, args: Any) -> str | None:
    """Identifiant de slot numérique (digital.slot) ou None."""
    if str(domain) == "digital" and str(pred) == "slot":
        seq = list(args) if isinstance(args, (list, tuple)) else [args]
        if seq:
            return str(seq[0])
    return None


def _is_numeric_atom(domain: str, pred: str, args: Any, value: Any) -> bool:
    if _slot_id(domain, pred, args) is not None and _num(value) is not None:
        return True
    return False


# --------------------------------------------------------------------------
# Backend
# --------------------------------------------------------------------------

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
        _transitions.clear()
        _drift.clear()
        _last_state.clear()
        _last_write.clear()


def clear_passive(user_id: str) -> None:
    """Efface transitions, dérives et état local d'un utilisateur."""
    uid = _uid(user_id)
    with _LOCK:
        for key in [k for k in _transitions if k[0] == uid]:
            _transitions.pop(key, None)
        for key in [k for k in _drift if k[0] == uid]:
            _drift.pop(key, None)
        for key in [k for k in _last_state if k[0] == uid]:
            _last_state.pop(key, None)
        for key in [k for k in _last_write if k[0] == uid]:
            _last_write.pop(key, None)
    if _use_memory():
        return
    try:
        conn = _pg_conn()
    except Exception:
        return
    try:
        conn.execute("DELETE FROM monde_passive_transitions WHERE user_id = %s", (uid,))
        conn.execute("DELETE FROM monde_passive_drift WHERE user_id = %s", (uid,))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        conn.close()


def _pg_conn():
    """Connexion. Tables créées au premier accès (même DDL que 0034)."""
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
# Normalisation d'atomes / lignes
# --------------------------------------------------------------------------

def _normalize_row(row: Any) -> dict[str, Any] | None:
    """Atom ou dict → {domain, pred, args, value}."""
    if row is None:
        return None
    if hasattr(row, "domain") and hasattr(row, "pred"):
        return {
            "domain": str(row.domain),
            "pred": str(row.pred),
            "args": list(row.args) if row.args is not None else [],
            "value": None if row.value is None else str(row.value),
        }
    if not isinstance(row, dict):
        return None
    domain = str(row.get("domain") or ("physical" if row.get("pred") else ""))
    pred = str(row.get("pred") or "")
    if not pred:
        return None
    args = row.get("args") or ()
    if not isinstance(args, (list, tuple)):
        args = (args,)
    val = row.get("value")
    return {
        "domain": domain or "physical",
        "pred": pred,
        "args": [str(a) for a in args],
        "value": None if val is None else str(val),
        "observed_at": row.get("observed_at"),
        "expires_at": row.get("expires_at"),
    }


def _parse_atoms(atoms_or_rows: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in atoms_or_rows or []:
        norm = _normalize_row(row)
        if norm is not None:
            out.append(norm)
    return out


# --------------------------------------------------------------------------
# Welford + oubli
# --------------------------------------------------------------------------

def welford_update(
    n: float,
    mean: float,
    m2: float,
    x: float,
    *,
    decay: float = 1.0,
) -> tuple[float, float, float]:
    """Une observation ``x`` après oubli ``decay`` sur ``(n, m2)``."""
    f = max(0.0, float(decay))
    n_d = float(n) * f
    m2_d = float(m2) * f
    mean_d = float(mean)
    n_new = n_d + 1.0
    delta = float(x) - mean_d
    mean_new = mean_d + delta / n_new
    delta2 = float(x) - mean_new
    m2_new = m2_d + delta * delta2
    return n_new, mean_new, m2_new


def rate_sigma(n: float, m2: float) -> float:
    if n <= 1.0 or m2 <= 0.0:
        return 0.0
    return math.sqrt(m2 / (n - 1.0))


# --------------------------------------------------------------------------
# Stockage transitions / dérive
# --------------------------------------------------------------------------

def _load_transitions(
    uid: str, domain: str, pred: str, akey: str
) -> dict[tuple[str, str, str], dict[str, float]]:
    """Clé (from, to, bucket) → {n, last_at}."""
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT from_val, to_val, dt_bucket, n, last_at "
                    "FROM monde_passive_transitions "
                    "WHERE user_id = %s AND domain = %s AND pred = %s AND args_key = %s",
                    (uid, domain, pred, akey),
                ).fetchall()
                out: dict[tuple[str, str, str], dict[str, float]] = {}
                for r in rows or []:
                    r = dict(r)
                    out[(str(r["from_val"]), str(r["to_val"]), str(r["dt_bucket"]))] = {
                        "n": float(r["n"] or 0.0),
                        "last_at": float(r["last_at"] or 0.0),
                    }
                return out
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    with _LOCK:
        return {
            (k[4], k[5], k[6]): dict(v)
            for k, v in _transitions.items()
            if k[0] == uid and k[1] == domain and k[2] == pred and k[3] == akey
        }


def _save_transitions(
    uid: str,
    domain: str,
    pred: str,
    akey: str,
    rows: dict[tuple[str, str, str], dict[str, float]],
) -> str:
    if not rows:
        return "memory" if _use_memory() else "postgres"
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                sql = (
                    "INSERT INTO monde_passive_transitions "
                    "(user_id, domain, pred, args_key, from_val, to_val, dt_bucket, n, last_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (user_id, domain, pred, args_key, from_val, to_val, dt_bucket) "
                    "DO UPDATE SET n = EXCLUDED.n, last_at = EXCLUDED.last_at"
                )
                for (fr, to, bucket), row in rows.items():
                    conn.execute(
                        sql,
                        (
                            uid,
                            domain,
                            pred,
                            akey,
                            fr,
                            to,
                            bucket,
                            float(row["n"]),
                            float(row["last_at"]),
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
        for (fr, to, bucket), row in rows.items():
            _transitions[(uid, domain, pred, akey, fr, to, bucket)] = dict(row)
    return "memory"


def _load_drift(uid: str, slot: str) -> dict[str, float] | None:
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                row = conn.execute(
                    "SELECT n, mean_rate, m2, last_value, last_at "
                    "FROM monde_passive_drift WHERE user_id = %s AND slot = %s",
                    (uid, slot),
                ).fetchone()
                if row:
                    r = dict(row)
                    return {k: float(r.get(k) or 0.0) for k in ("n", "mean_rate", "m2", "last_value", "last_at")}
                return None
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    with _LOCK:
        row = _drift.get((uid, slot))
        return dict(row) if row else None


def _save_drift_batch(uid: str, rows: dict[str, dict[str, float]]) -> str:
    if not rows:
        return "memory" if _use_memory() else "postgres"
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                sql = (
                    "INSERT INTO monde_passive_drift "
                    "(user_id, slot, n, mean_rate, m2, last_value, last_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (user_id, slot) "
                    "DO UPDATE SET n = EXCLUDED.n, mean_rate = EXCLUDED.mean_rate, "
                    "m2 = EXCLUDED.m2, last_value = EXCLUDED.last_value, last_at = EXCLUDED.last_at"
                )
                for slot, row in rows.items():
                    conn.execute(
                        sql,
                        (
                            uid,
                            slot,
                            float(row["n"]),
                            float(row["mean_rate"]),
                            float(row["m2"]),
                            float(row["last_value"]),
                            float(row["last_at"]),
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
        for slot, row in rows.items():
            _drift[(uid, slot)] = dict(row)
    return "memory"


def _allowed_write(uid: str, domain: str, pred: str, akey: str, now: float) -> bool:
    key = (uid, domain, pred, akey)
    with _LOCK:
        last = _last_write.get(key)
        if last is not None and now - last < MIN_WRITE_GAP_S:
            return False
        _last_write[key] = now
        return True


# --------------------------------------------------------------------------
# Mise à jour interne
# --------------------------------------------------------------------------

def _bump_transition(
    uid: str,
    domain: str,
    pred: str,
    akey: str,
    from_val: str,
    to_val: str,
    bucket: str,
    now: float,
    pending: dict[tuple[str, str, str, str], dict[tuple[str, str, str], dict[str, float]]],
) -> None:
    flux = (uid, domain, pred, akey)
    rows = pending.get(flux)
    if rows is None:
        rows = _load_transitions(uid, domain, pred, akey)
        pending[flux] = rows
    cell = rows.get((from_val, to_val, bucket))
    if cell:
        f = decay_factor(float(cell.get("last_at") or 0.0), now)
        n = float(cell.get("n") or 0.0) * f + 1.0
    else:
        n = 1.0
    rows[(from_val, to_val, bucket)] = {"n": n, "last_at": now}


def _bump_drift(
    uid: str,
    slot: str,
    value: float,
    now: float,
    pending: dict[str, dict[str, float]],
) -> None:
    row = pending.get(slot)
    if row is None:
        loaded = _load_drift(uid, slot)
        row = dict(loaded) if loaded else {
            "n": 0.0,
            "mean_rate": 0.0,
            "m2": 0.0,
            "last_value": value,
            "last_at": 0.0,
        }
        pending[slot] = row
    last_at = float(row.get("last_at") or 0.0)
    last_val = float(row.get("last_value") or 0.0)
    if last_at > 0.0 and now > last_at:
        dt_h = (now - last_at) / 3600.0
        if dt_h > 0.0:
            rate = (value - last_val) / dt_h
            f = decay_factor(last_at, now)
            n, mean, m2 = welford_update(
                float(row.get("n") or 0.0),
                float(row.get("mean_rate") or 0.0),
                float(row.get("m2") or 0.0),
                rate,
                decay=f,
            )
            row["n"] = n
            row["mean_rate"] = mean
            row["m2"] = m2
    row["last_value"] = value
    row["last_at"] = now


def _decayed_n(row: dict[str, float], now: float) -> float:
    f = decay_factor(float(row.get("last_at") or 0.0), now)
    return float(row.get("n") or 0.0) * f


# --------------------------------------------------------------------------
# API publique
# --------------------------------------------------------------------------

def observe(
    user_id: str,
    atoms_or_rows: Any,
    *,
    source: str = "default",
    now: float | None = None,
) -> dict[str, Any]:
    """Compare à l'état précédent du flux ``source`` et met à jour les modèles.

    Aucune exception ne sort : en cas d'erreur, ``{"ok": False, ...}``.
    """
    try:
        return _observe(user_id, atoms_or_rows, source=source, now=now)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _observe(
    user_id: str,
    atoms_or_rows: Any,
    *,
    source: str,
    now: float | None,
) -> dict[str, Any]:
    uid = _uid(user_id)
    t = now_ts(now)
    src = (source or "default").strip() or "default"
    current = _parse_atoms(atoms_or_rows)
    cur_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in current:
        key = _flux_key(row["domain"], row["pred"], row["args"])
        cur_map[key] = row

    state_key = (uid, src)
    with _LOCK:
        prev_map = dict(_last_state.get(state_key) or {})

    pending_tr: dict[tuple[str, str, str, str], dict[tuple[str, str, str], dict[str, float]]] = {}
    pending_dr: dict[str, dict[str, float]] = {}
    n_tr = n_dr = 0
    # Clés acceptées pour ce tick (anti-bavardage) : seules elles avancent l'état local.
    accepted: set[tuple[str, str, str]] = set()

    for key, row in cur_map.items():
        domain, pred, akey = key
        if not _allowed_write(uid, domain, pred, akey, t):
            continue
        accepted.add(key)
        prev = prev_map.get(key)
        if prev is None:
            # Première vue : ancre la dérive numérique sans transition (pas de Δt).
            if _is_numeric_atom(domain, pred, row["args"], row.get("value")):
                slot = _slot_id(domain, pred, row["args"])
                val = _num(row.get("value"))
                if slot is not None and val is not None:
                    loaded = _load_drift(uid, slot)
                    if loaded:
                        pending_dr[slot] = dict(loaded)
                        pending_dr[slot]["last_value"] = val
                        pending_dr[slot]["last_at"] = t
                    else:
                        pending_dr[slot] = {
                            "n": 0.0,
                            "mean_rate": 0.0,
                            "m2": 0.0,
                            "last_value": val,
                            "last_at": t,
                        }
                    n_dr += 1
            continue
        dt = max(0.0, t - float(prev.get("at") or t))
        bucket = dt_bucket(dt)
        if _is_numeric_atom(domain, pred, row["args"], row.get("value")) and _num(
            prev.get("value")
        ) is not None:
            slot = _slot_id(domain, pred, row["args"])
            val = _num(row.get("value"))
            if slot is not None and val is not None:
                _bump_drift(uid, slot, val, t, pending_dr)
                n_dr += 1
        else:
            fr = band_value(prev.get("value"))
            to = band_value(row.get("value"))
            _bump_transition(uid, domain, pred, akey, fr, to, bucket, t, pending_tr)
            n_tr += 1

    stores: list[str] = []
    for (u, domain, pred, akey), rows in pending_tr.items():
        stores.append(_save_transitions(u, domain, pred, akey, rows))
    if pending_dr:
        stores.append(_save_drift_batch(uid, pending_dr))

    # État local : on conserve l'ancien pour les clés rate-limitées (Δt correct ensuite).
    new_state: dict[tuple[str, str, str], dict[str, Any]] = dict(prev_map)
    for key, row in cur_map.items():
        if key not in accepted and key in prev_map:
            continue
        new_state[key] = {
            "domain": row["domain"],
            "pred": row["pred"],
            "args": list(row["args"]),
            "value": row.get("value"),
            "at": t,
        }
    # Première vue même sans « accepted » numérique déjà gérée : clés nouvelles hors limite
    # restent absentes jusqu'au prochain tick autorisé (prev manquant → ancre alors).
    with _LOCK:
        _last_state[state_key] = new_state

    store = "memory"
    if stores and all(s == "postgres" for s in stores):
        store = "postgres"
    elif any(s == "postgres" for s in stores) and any(s == "memory" for s in stores):
        store = "mixed"
    elif stores:
        store = stores[0]
    return {
        "ok": True,
        "n_transitions": n_tr,
        "n_drift": n_dr,
        "store": store,
        "n_seen": len(cur_map),
    }


def observe_expiry(
    user_id: str,
    row: Any,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Enregistre ``valeur → expiré`` pour un fait physique dont le TTL est passé."""
    try:
        return _observe_expiry(user_id, row, now=now)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _observe_expiry(user_id: str, row: Any, *, now: float | None) -> dict[str, Any]:
    uid = _uid(user_id)
    t = now_ts(now)
    norm = _normalize_row(row)
    if norm is None:
        return {"ok": False, "error": "ligne invalide"}
    domain = norm["domain"] or "physical"
    pred = norm["pred"]
    akey = args_key(norm["args"])
    if not _allowed_write(uid, domain, pred, akey, t):
        return {"ok": True, "skipped": "rate_limit"}
    observed = _num(norm.get("observed_at"))
    expires = _num(norm.get("expires_at"))
    if observed is not None:
        dt = max(0.0, t - observed)
    elif expires is not None:
        dt = max(0.0, t - (expires - 1.0))
    else:
        dt = 30.0
    bucket = dt_bucket(dt)
    fr = band_value(norm.get("value"))
    pending: dict[tuple[str, str, str, str], dict[tuple[str, str, str], dict[str, float]]] = {}
    _bump_transition(uid, domain, pred, akey, fr, EXPIRE_VAL, bucket, t, pending)
    store = "memory"
    for (u, d, p, a), rows in pending.items():
        store = _save_transitions(u, d, p, a, rows)
    # Retire de l'état local des flux.
    with _LOCK:
        key = _flux_key(domain, pred, norm["args"])
        for sk in [k for k in _last_state if k[0] == uid]:
            _last_state[sk].pop(key, None)
    return {"ok": True, "from": fr, "to": EXPIRE_VAL, "dt_bucket": bucket, "store": store}


def expected_change(
    user_id: str,
    atom_ref: Any,
    horizon_s: float,
    current_value: Any,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Prévision passive sur ``horizon_s``.

    ``atom_ref`` : ``(domain, pred, args)``, ``Atom``, ou dict.
    """
    try:
        return _expected_change(user_id, atom_ref, horizon_s, current_value, now=now)
    except Exception:
        return {
            "p_change": 0.0,
            "p_expired": 0.0,
            "expected_value": current_value,
            "sigma": 0.0,
            "n_eff": 0.0,
            "basis": "inconnu",
        }


def _ref_parts(atom_ref: Any) -> tuple[str, str, tuple[str, ...]]:
    if isinstance(atom_ref, tuple) and len(atom_ref) >= 3:
        args = atom_ref[2]
        if not isinstance(args, tuple):
            args = tuple(str(a) for a in (args or ()))
        else:
            args = tuple(str(a) for a in args)
        return str(atom_ref[0]), str(atom_ref[1]), args
    if hasattr(atom_ref, "domain"):
        return str(atom_ref.domain), str(atom_ref.pred), tuple(str(a) for a in atom_ref.args)
    if isinstance(atom_ref, dict):
        return (
            str(atom_ref.get("domain") or ""),
            str(atom_ref.get("pred") or ""),
            tuple(str(a) for a in (atom_ref.get("args") or ())),
        )
    return "", "", ()


def _expected_change(
    user_id: str,
    atom_ref: Any,
    horizon_s: float,
    current_value: Any,
    *,
    now: float | None,
) -> dict[str, Any]:
    uid = _uid(user_id)
    t = now_ts(now)
    domain, pred, args = _ref_parts(atom_ref)
    akey = args_key(args)
    horizon = max(0.0, float(horizon_s))
    bucket = dt_bucket(horizon)

    # Dérive numérique ?
    slot = _slot_id(domain, pred, args)
    cur_n = _num(current_value)
    if slot is not None and cur_n is not None:
        row = _load_drift(uid, slot)
        if not row:
            return {
                "p_change": 0.0,
                "p_expired": 0.0,
                "expected_value": cur_n,
                "sigma": 0.0,
                "n_eff": 0.0,
                "basis": "inconnu",
            }
        f = decay_factor(float(row.get("last_at") or 0.0), t)
        n_eff = float(row.get("n") or 0.0) * f
        mean = float(row.get("mean_rate") or 0.0)
        m2 = float(row.get("m2") or 0.0) * f
        sigma_rate = rate_sigma(n_eff, m2)
        hours = horizon / 3600.0
        expected = cur_n + mean * hours
        sigma = sigma_rate * hours
        basis = f"passif(n={int(round(n_eff))})" if n_eff >= MIN_N_EFF else "inconnu"
        p_change = 0.0
        if basis.startswith("passif(") and (abs(mean * hours) > 1e-9 or sigma > 0):
            p_change = min(1.0, abs(mean * hours) / (abs(cur_n) + 1.0 + sigma))
        return {
            "p_change": round(p_change, 4),
            "p_expired": 0.0,
            "expected_value": round(expected, 6),
            "sigma": round(sigma, 6),
            "n_eff": round(n_eff, 3),
            "basis": basis,
            "kind": "drift",
            "mean_rate": round(mean, 6),
        }

    # Transitions discrètes.
    rows = _load_transitions(uid, domain, pred, akey)
    total = 0.0
    to_other = 0.0
    to_expired = 0.0
    from_band = band_value(current_value)
    for (fr, to, bkt), row in rows.items():
        if bkt != bucket:
            continue
        if from_band and fr != from_band:
            continue
        n = _decayed_n(row, t)
        if n <= 0:
            continue
        total += n
        if to == EXPIRE_VAL:
            to_expired += n
        elif to != fr:
            to_other += n
    # Si pas de filtre from utile, totaliser la tranche entière.
    if total <= 0:
        for (fr, to, bkt), row in rows.items():
            if bkt != bucket:
                continue
            n = _decayed_n(row, t)
            if n <= 0:
                continue
            total += n
            if to == EXPIRE_VAL:
                to_expired += n
            elif to != fr:
                to_other += n
    n_eff = total
    basis = f"passif(n={int(round(n_eff))})" if n_eff >= MIN_N_EFF else "inconnu"
    if total > 0:
        p_change = to_other / total
        p_expired = to_expired / total
    else:
        p_change = p_expired = 0.0
    return {
        "p_change": round(p_change, 4),
        "p_expired": round(p_expired, 4),
        "expected_value": current_value,
        "sigma": 0.0,
        "n_eff": round(n_eff, 3),
        "basis": basis,
        "kind": "transition",
    }


def explains(
    user_id: str,
    before_atom: Any,
    after_atom: Any,
    dt_s: float,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Le changement est-il explicable par la dynamique passive ?"""
    try:
        return _explains(user_id, before_atom, after_atom, dt_s, now=now)
    except Exception:
        return None


def _explains(
    user_id: str,
    before_atom: Any,
    after_atom: Any,
    dt_s: float,
    *,
    now: float | None,
) -> dict[str, Any] | None:
    uid = _uid(user_id)
    t = now_ts(now)
    before = _normalize_row(before_atom)
    after = _normalize_row(after_atom) if after_atom is not None else None
    if before is None:
        return None
    domain, pred, args = before["domain"], before["pred"], before["args"]
    akey = args_key(args)
    dt = max(0.0, float(dt_s))
    bucket = dt_bucket(dt)

    # Expiration TTL : after absent ou valeur « expiré ».
    after_val = None if after is None else after.get("value")
    if after is None or str(after_val) == EXPIRE_VAL:
        # Toujours expliqué s'il s'agit d'une disparition physique / TTL.
        if before.get("domain") == "physical" or after_val == EXPIRE_VAL:
            return {
                "kind": "ttl",
                "p": 1.0,
                "detail": f"{band_value(before.get('value'))} → {EXPIRE_VAL}",
            }

    # Dérive numérique.
    slot = _slot_id(domain, pred, args)
    b_n = _num(before.get("value"))
    a_n = _num(after_val) if after is not None else None
    if slot is not None and b_n is not None and a_n is not None:
        row = _load_drift(uid, slot)
        if not row:
            return None
        f = decay_factor(float(row.get("last_at") or 0.0), t)
        n_eff = float(row.get("n") or 0.0) * f
        if n_eff < MIN_N_EFF:
            return None
        mean = float(row.get("mean_rate") or 0.0)
        m2 = float(row.get("m2") or 0.0) * f
        sigma_rate = rate_sigma(n_eff, m2)
        hours = dt / 3600.0
        expected = b_n + mean * hours
        sigma = sigma_rate * hours
        tol = DRIFT_SIGMA_K * sigma + DRIFT_MIN_TOL
        if abs(a_n - expected) <= tol:
            return {
                "kind": "drift",
                "p": round(min(1.0, 1.0 - abs(a_n - expected) / (tol + 1e-9)), 4),
                "detail": f"attendu {round(expected, 3)} ± {round(tol, 3)}, observé {a_n}",
            }
        return None

    # Transition discrète.
    if after is None:
        return None
    fr = band_value(before.get("value"))
    to = band_value(after.get("value"))
    rows = _load_transitions(uid, domain, pred, akey)
    total = 0.0
    hit = 0.0
    for (f_val, t_val, bkt), row in rows.items():
        if bkt != bucket:
            continue
        n = _decayed_n(row, t)
        if n <= 0:
            continue
        if fr and f_val != fr:
            continue
        total += n
        if t_val == to:
            hit += n
    if total < MIN_N_EFF:
        return None
    p = hit / total if total else 0.0
    if p >= TRANSITION_P_MIN:
        return {
            "kind": "transition",
            "p": round(p, 4),
            "detail": f"{fr} → {to} ({bucket})",
        }
    return None


def summary(user_id: str, *, now: float | None = None, top: int = 8) -> dict[str, Any]:
    """Résumé API : dérives et transitions les plus fréquentes."""
    uid = _uid(user_id)
    t = now_ts(now)
    drifts: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []

    # Dérives.
    if _use_memory():
        with _LOCK:
            drift_rows = [(k[1], dict(v)) for k, v in _drift.items() if k[0] == uid]
    else:
        drift_rows = []
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT slot, n, mean_rate, m2, last_value, last_at "
                    "FROM monde_passive_drift WHERE user_id = %s",
                    (uid,),
                ).fetchall()
                drift_rows = [
                    (
                        str(dict(r)["slot"]),
                        {k: float(dict(r).get(k) or 0.0) for k in ("n", "mean_rate", "m2", "last_value", "last_at")},
                    )
                    for r in (rows or [])
                ]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
        if not drift_rows:
            with _LOCK:
                drift_rows = [(k[1], dict(v)) for k, v in _drift.items() if k[0] == uid]

    for slot, row in drift_rows:
        f = decay_factor(float(row.get("last_at") or 0.0), t)
        n_eff = float(row.get("n") or 0.0) * f
        m2 = float(row.get("m2") or 0.0) * f
        drifts.append(
            {
                "slot": slot,
                "mean_rate": round(float(row.get("mean_rate") or 0.0), 6),
                "sigma": round(rate_sigma(n_eff, m2), 6),
                "n_eff": round(n_eff, 3),
                "last_value": float(row.get("last_value") or 0.0),
                "basis": f"passif(n={int(round(n_eff))})" if n_eff >= MIN_N_EFF else "inconnu",
            }
        )
    drifts.sort(key=lambda r: -r["n_eff"])

    # Transitions.
    if _use_memory():
        with _LOCK:
            tr_rows = [
                (k[1], k[2], k[3], k[4], k[5], k[6], dict(v))
                for k, v in _transitions.items()
                if k[0] == uid
            ]
    else:
        tr_rows = []
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT domain, pred, args_key, from_val, to_val, dt_bucket, n, last_at "
                    "FROM monde_passive_transitions WHERE user_id = %s",
                    (uid,),
                ).fetchall()
                for r in rows or []:
                    r = dict(r)
                    tr_rows.append(
                        (
                            str(r["domain"]),
                            str(r["pred"]),
                            str(r["args_key"]),
                            str(r["from_val"]),
                            str(r["to_val"]),
                            str(r["dt_bucket"]),
                            {"n": float(r["n"] or 0), "last_at": float(r["last_at"] or 0)},
                        )
                    )
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
        if not tr_rows:
            with _LOCK:
                tr_rows = [
                    (k[1], k[2], k[3], k[4], k[5], k[6], dict(v))
                    for k, v in _transitions.items()
                    if k[0] == uid
                ]

    for domain, pred, akey, fr, to, bucket, row in tr_rows:
        n_eff = _decayed_n(row, t)
        if n_eff <= 0:
            continue
        transitions.append(
            {
                "domain": domain,
                "pred": pred,
                "args_key": akey,
                "from": fr,
                "to": to,
                "dt_bucket": bucket,
                "n_eff": round(n_eff, 3),
            }
        )
    transitions.sort(key=lambda r: -r["n_eff"])

    return {
        "ok": True,
        "user_id": uid,
        "drifts": drifts[: max(1, int(top))],
        "transitions": transitions[: max(1, int(top))],
        "n_drifts": len(drifts),
        "n_transitions": len(transitions),
    }


def memory_snapshot() -> dict[str, Any]:
    """Inspection tests : contenu mémoire (pas de valeurs brutes hors agrégats)."""
    with _LOCK:
        return {
            "transitions": {str(k): dict(v) for k, v in _transitions.items()},
            "drift": {str(k): dict(v) for k, v in _drift.items()},
            "last_state_keys": sorted(str(k) for k in _last_state),
            "n_last_write": len(_last_write),
        }
