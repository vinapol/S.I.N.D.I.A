"""Statistiques par action : ce que l'expérience dit des prédictions.

Trois signaux séparés, jamais mélangés :

- **modèle** (``k_confirmed`` / ``k_partial`` / ``k_contradicted``) : la
  prédiction était-elle juste ? Par action (``effect_key = ""``) et par effet
  (``add:digital:file``…). Une comparaison ``unverifiable`` ne compte pas.
- **exécution** (``n_exec`` / ``k_run_failed``) : l'exécuteur a-t-il planté ?
  Ça ne touche pas la fiabilité du modèle, mais ça baisse la priorité.
- **préférence** (``n_decided`` / ``k_rejected``) : un refus dans le popup est
  une préférence. Il baisse la priorité, jamais la fiabilité du modèle.

Lissage Beta autour d'un prior par exécuteur (``EXECUTOR_PRIORS``), borne
basse de Wilson pour classer, et oubli exponentiel (demi-vie 30 jours) :
chaque compteur est multiplié par ``0.5 ** (Δt / demi-vie)`` avant ajout.

Persistance : table ``monde_action_stats`` (migration 0032), repli mémoire si
Postgres est absent ou si la file HITL est en mode mémoire (tests).
L'heure vient de ``core.horloge.maintenant`` (``SINDIA_NOW``) ou de ``now=``.
"""

from __future__ import annotations

import math
import os
import threading
from datetime import timezone
from typing import Any

from world.prediction import STATS_MIN_N, prior_for

HALF_LIFE_S = 30 * 24 * 3600.0
PRIOR_STRENGTH = 2.0  # poids du prior, en essais fictifs
MIN_N = STATS_MIN_N  # en dessous, la prédiction garde le prior
Z = 1.96
EXEC_PRIOR = 0.95
ACCEPT_PRIOR = 0.8
# Demi-vie dédiée à ``planning_priority`` (refus humains seulement).
DEFAULT_PLANNING_DECAY_DAYS = 14.0

COUNTERS = (
    "n_model",
    "k_confirmed",
    "k_partial",
    "k_contradicted",
    "n_exec",
    "k_run_failed",
    "n_decided",
    "k_rejected",
    "sum_surprise",
)

_ENSURE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS monde_action_stats (
        user_id TEXT NOT NULL,
        action TEXT NOT NULL,
        effect_key TEXT NOT NULL DEFAULT '',
        n_model DOUBLE PRECISION NOT NULL DEFAULT 0,
        k_confirmed DOUBLE PRECISION NOT NULL DEFAULT 0,
        k_partial DOUBLE PRECISION NOT NULL DEFAULT 0,
        k_contradicted DOUBLE PRECISION NOT NULL DEFAULT 0,
        n_exec DOUBLE PRECISION NOT NULL DEFAULT 0,
        k_run_failed DOUBLE PRECISION NOT NULL DEFAULT 0,
        n_decided DOUBLE PRECISION NOT NULL DEFAULT 0,
        k_rejected DOUBLE PRECISION NOT NULL DEFAULT 0,
        sum_surprise DOUBLE PRECISION NOT NULL DEFAULT 0,
        last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
        last_decided_at DOUBLE PRECISION NOT NULL DEFAULT 0,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, action, effect_key)
    )
    """,
    """
    ALTER TABLE monde_action_stats
    ADD COLUMN IF NOT EXISTS last_decided_at DOUBLE PRECISION NOT NULL DEFAULT 0
    """,
)

_LOCK = threading.Lock()
_memory: dict[tuple[str, str, str], dict[str, float]] = {}
# "auto" : Postgres si joignable (et file HITL hors mode mémoire). "memory" : tests.
_backend = "auto"
_schema_ready = False


# --------------------------------------------------------------------------
# Horloge, oubli, formules
# --------------------------------------------------------------------------

def now_ts(now: float | None = None) -> float:
    if now is not None:
        return float(now)
    from core.horloge import maintenant

    t = maintenant()
    if t.tzinfo is None:
        return t.timestamp()
    return t.astimezone(timezone.utc).timestamp()


def decay_factor(last_at: float, now: float, half_life_s: float = HALF_LIFE_S) -> float:
    if last_at <= 0 or now <= last_at:
        return 1.0
    return 0.5 ** ((now - last_at) / half_life_s)


def decayed(row: dict[str, float] | None, now: float) -> dict[str, float]:
    base = {c: 0.0 for c in COUNTERS}
    base["last_at"] = 0.0
    base["last_decided_at"] = 0.0
    if not row:
        return base
    f = decay_factor(float(row.get("last_at") or 0.0), now)
    out = {c: float(row.get(c) or 0.0) * f for c in COUNTERS}
    out["last_at"] = float(row.get("last_at") or 0.0)
    out["last_decided_at"] = float(row.get("last_decided_at") or 0.0)
    return out


def beta_mean(successes: float, n: float, prior: float, strength: float = PRIOR_STRENGTH) -> float:
    """Moyenne a posteriori d'une Beta(prior·S, (1−prior)·S)."""
    return (successes + prior * strength) / (n + strength)


def wilson_lower(successes: float, n: float, z: float = Z) -> float:
    """Borne basse de Wilson (95 %). Accepte des comptes décrus (réels)."""
    if n <= 0:
        return 0.0
    p = min(1.0, max(0.0, successes / n))
    denom = 1.0 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / denom)


def model_successes(row: dict[str, float]) -> float:
    return float(row.get("k_confirmed") or 0.0) + 0.5 * float(row.get("k_partial") or 0.0)


# --------------------------------------------------------------------------
# Stockage
# --------------------------------------------------------------------------

def set_stats_backend(mode: str) -> None:
    global _backend, _schema_ready
    if mode not in {"auto", "memory"}:
        raise ValueError("backend ∈ {auto, memory}")
    _backend = mode
    _schema_ready = False


def stats_backend() -> str:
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
        _memory.clear()


def _pg_conn():
    """Connexion. La table est créée au premier accès (même DDL que 0032)."""
    global _schema_ready
    from db import get_connection

    conn = get_connection()
    if not _schema_ready:
        for stmt in _ENSURE_SQL:
            conn.execute(stmt)
        conn.commit()
        _schema_ready = True
    return conn


def planning_decay_days() -> float:
    """Demi-vie (jours) pour la priorité de planification — ``PLANNING_DECAY_DAYS``."""
    raw = os.environ.get("PLANNING_DECAY_DAYS", str(DEFAULT_PLANNING_DECAY_DAYS))
    try:
        days = float(raw or DEFAULT_PLANNING_DECAY_DAYS)
    except (TypeError, ValueError):
        days = DEFAULT_PLANNING_DECAY_DAYS
    return max(0.01, days)


def planning_decay_half_life_s() -> float:
    return planning_decay_days() * 24 * 3600.0


def _uid(user_id: str | None) -> str:
    """Identité : jeton lié (``auth.bind_user``) sinon argument ; jamais ``\"default\"``."""
    from auth.bind_user import resolve_user_id

    return resolve_user_id(user_id)


def _memory_rows(uid: str, action: str) -> dict[str, dict[str, float]]:
    with _LOCK:
        return {k[2]: dict(v) for k, v in _memory.items() if k[0] == uid and k[1] == action}


def _load(user_id: str, action: str) -> tuple[dict[str, dict[str, float]], str]:
    """Lignes brutes (non décrues) par ``effect_key``, et le stockage lu."""
    uid = _uid(user_id)
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT effect_key, "
                    + ", ".join(COUNTERS)
                    + ", last_at, last_decided_at "
                    "FROM monde_action_stats WHERE user_id = %s AND action = %s",
                    (uid, action),
                ).fetchall()
                out: dict[str, dict[str, float]] = {}
                for r in rows or []:
                    r = dict(r)
                    key = str(r.pop("effect_key"))
                    out[key] = {k: float(v or 0.0) for k, v in r.items()}
                return out, "postgres"
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    return _memory_rows(uid, action), "memory"


def _save(user_id: str, action: str, rows: dict[str, dict[str, float]]) -> str:
    uid = _uid(user_id)
    if not _use_memory():
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                cols = ", ".join(COUNTERS)
                marks = ", ".join(["%s"] * (len(COUNTERS) + 5))
                updates = ", ".join(
                    f"{c} = EXCLUDED.{c}"
                    for c in (*COUNTERS, "last_at", "last_decided_at")
                )
                sql = (
                    f"INSERT INTO monde_action_stats "
                    f"(user_id, action, effect_key, {cols}, last_at, last_decided_at) "
                    f"VALUES ({marks}) ON CONFLICT (user_id, action, effect_key) "
                    f"DO UPDATE SET {updates}, updated_at = CURRENT_TIMESTAMP"
                )
                for key, row in rows.items():
                    conn.execute(
                        sql,
                        (
                            uid,
                            action,
                            key,
                            *[float(row.get(c) or 0.0) for c in COUNTERS],
                            float(row.get("last_at") or 0.0),
                            float(row.get("last_decided_at") or 0.0),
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
        for key, row in rows.items():
            _memory[(uid, action, key)] = dict(row)
    return "memory"


def clear_stats(user_id: str) -> None:
    """Efface les statistiques d'un utilisateur (tests, remise à zéro)."""
    uid = _uid(user_id)
    with _LOCK:
        for key in [k for k in _memory if k[0] == uid]:
            _memory.pop(key, None)
    if _use_memory():
        return
    try:
        conn = _pg_conn()
    except Exception:
        return
    try:
        conn.execute("DELETE FROM monde_action_stats WHERE user_id = %s", (uid,))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        conn.close()


def _bump(
    user_id: str,
    action: str,
    increments: dict[str, dict[str, float]],
    now: float,
    *,
    decided: bool = False,
) -> str:
    rows, _ = _load(user_id, action)
    changed: dict[str, dict[str, float]] = {}
    for key, inc in increments.items():
        prev = rows.get(key) or {}
        row = decayed(prev, now)
        # Préserver l'horodatage de décision (I19) hors decay des compteurs.
        row["last_decided_at"] = float(prev.get("last_decided_at") or 0.0)
        for counter, value in inc.items():
            row[counter] = row.get(counter, 0.0) + float(value)
        row["last_at"] = now
        if decided:
            row["last_decided_at"] = now
        changed[key] = row
    return _save(user_id, action, changed)


# --------------------------------------------------------------------------
# Mise à jour
# --------------------------------------------------------------------------

def effect_key(atom: dict, effect: str = "add") -> str:
    return f"{effect}:{atom.get('domain') or ''}:{atom.get('pred') or ''}"


def record_outcome(
    user_id: str,
    action: str,
    outcome: dict[str, Any] | None,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Après ``execute_and_verify``. Une action modèle seulement ne compte pas."""
    outcome = outcome or {}
    if not outcome.get("real"):
        return {"ok": True, "recorded": False, "why": "modèle seulement"}
    comp = outcome.get("comparison") or {}
    klass = str(comp.get("class") or "")
    top: dict[str, float] = {"n_exec": 1.0}
    inc: dict[str, dict[str, float]] = {"": top}
    if klass == "run_failed":
        top["k_run_failed"] = 1.0
    elif klass in {"confirmed", "partial", "contradicted"}:
        top["n_model"] = 1.0
        top[f"k_{klass}"] = 1.0
        top["sum_surprise"] = float(comp.get("surprise_bits") or 0.0)
        for check in outcome.get("checks") or []:
            ok = check.get("ok")
            atom = check.get("atom")
            if ok is None or not isinstance(atom, dict):
                continue
            key = effect_key(atom, str(check.get("effect") or "add"))
            row = inc.setdefault(key, {})
            row["n_model"] = row.get("n_model", 0.0) + 1.0
            name = "k_confirmed" if ok else "k_contradicted"
            row[name] = row.get(name, 0.0) + 1.0
    store = _bump(user_id, action, inc, now_ts(now))
    return {"ok": True, "recorded": True, "class": klass, "store": store}


def record_decision(
    user_id: str,
    action: str,
    *,
    accepted: bool,
    now: float | None = None,
) -> dict[str, Any]:
    """Approuver / Refuser dans le popup : préférence seulement."""
    inc = {"": {"n_decided": 1.0, "k_rejected": 0.0 if accepted else 1.0}}
    return {
        "ok": True,
        "store": _bump(user_id, action, inc, now_ts(now), decided=True),
    }


# --------------------------------------------------------------------------
# Lecture
# --------------------------------------------------------------------------

def summarize(row: dict[str, float], prior: float) -> dict[str, Any]:
    n = row["n_model"]
    s = model_successes(row)
    n_exec = row["n_exec"]
    ok_exec = max(0.0, n_exec - row["k_run_failed"])
    n_dec = row["n_decided"]
    accepted = max(0.0, n_dec - row["k_rejected"])
    return {
        "n_model": round(n, 3),
        "k_confirmed": round(row["k_confirmed"], 3),
        "k_partial": round(row["k_partial"], 3),
        "k_contradicted": round(row["k_contradicted"], 3),
        "model_mean": round(beta_mean(s, n, prior), 4),
        "model_lower": round(wilson_lower(s + prior * PRIOR_STRENGTH, n + PRIOR_STRENGTH), 4),
        "n_exec": round(n_exec, 3),
        "k_run_failed": round(row["k_run_failed"], 3),
        "exec_mean": round(beta_mean(ok_exec, n_exec, EXEC_PRIOR), 4),
        "exec_lower": round(
            wilson_lower(ok_exec + EXEC_PRIOR * PRIOR_STRENGTH, n_exec + PRIOR_STRENGTH), 4
        ),
        "n_decided": round(n_dec, 3),
        "k_rejected": round(row["k_rejected"], 3),
        "accept_mean": round(beta_mean(accepted, n_dec, ACCEPT_PRIOR), 4),
        "mean_surprise": round(row["sum_surprise"] / n, 3) if n > 0 else None,
    }


def action_stats(
    user_id: str,
    action: str,
    *,
    execution: dict | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Statistiques décrues à ``now`` : action entière et chaque effet."""
    t = now_ts(now)
    prior = prior_for(action, execution)
    rows, store = _load(user_id, action)
    top = decayed(rows.get(""), t)
    effects = {key: summarize(decayed(row, t), prior) for key, row in sorted(rows.items()) if key}
    return {
        "action": action,
        "prior": prior,
        "store": store,
        "has_data": any(top[c] > 0 for c in ("n_model", "n_exec", "n_decided")),
        "action_stats": summarize(top, prior),
        "effects": effects,
        "min_n": MIN_N,
    }


def planning_priority(
    user_id: str,
    action: str,
    *,
    execution: dict | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Priorité pour le planificateur : **refus humains seulement**.

    Les échecs modèle / exécution restent dans ``action_stats`` (fiabilité)
    mais ne pilotent plus le score de planification — seul ``k_rejected`` /
    ``n_decided`` compte, avec demi-vie ``PLANNING_DECAY_DAYS`` (défaut 14).
    Le plancher 0,25 est appliqué dans ``decision.apply_planning_priority``.
    """
    t = now_ts(now)
    # Infos modèle / exécution (décroissance stats classique) — diagnostic seulement.
    st = action_stats(user_id, action, execution=execution, now=now)
    a = st["action_stats"]
    model, exe = a["model_lower"], a["exec_lower"]

    rows, _ = _load(user_id, action)
    raw = rows.get("") or {}
    half = planning_decay_half_life_s()
    # I19 — demi-vie des refus depuis last_decided_at (pas last_at des exécutions).
    decided_ts = float(raw.get("last_decided_at") or 0.0) or float(
        raw.get("last_at") or 0.0
    )
    f = decay_factor(decided_ts, t, half)
    n_dec = float(raw.get("n_decided") or 0.0) * f
    k_rej = float(raw.get("k_rejected") or 0.0) * f
    accepted = max(0.0, n_dec - k_rej)
    pref = beta_mean(accepted, n_dec, ACCEPT_PRIOR)
    has_data = n_dec > 1e-12
    decay_d = planning_decay_days()
    return {
        "action": action,
        "score": round(pref, 4),
        "model": model,
        "execution": exe,
        "preference": round(pref, 4),
        "has_data": has_data,
        "decay_days": decay_d,
        "n_decided": round(n_dec, 3),
        "k_rejected": round(k_rej, 3),
        "reasons": [
            f"préférence {round(100 * pref)} % "
            f"({k_rej:g} refus humains sur {n_dec:g}, demi-vie {decay_d:g} j)",
        ],
    }
