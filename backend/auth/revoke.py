"""Révocation de jetons (jti) — Postgres + cache processus."""

from __future__ import annotations

import time

_CACHE: dict[str, float] = {}


def _purge_cache(now: float | None = None) -> None:
    t = now if now is not None else time.time()
    dead = [jti for jti, exp in _CACHE.items() if exp <= t]
    for jti in dead:
        _CACHE.pop(jti, None)


def revoke_jti(jti: str, expires_at: float) -> None:
    """Marque un jti comme révoqué jusqu'à ``expires_at`` (epoch s)."""
    raw = (jti or "").strip()
    if not raw:
        return
    exp = float(expires_at)
    _CACHE[raw] = exp
    try:
        from db import get_connection

        conn = get_connection()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_token_revoke (
                    jti TEXT PRIMARY KEY,
                    expires_at TIMESTAMPTZ NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO auth_token_revoke (jti, expires_at)
                VALUES (%s, to_timestamp(%s))
                ON CONFLICT (jti) DO UPDATE
                SET expires_at = EXCLUDED.expires_at
                """,
                (raw, exp),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()
    except Exception:
        pass


def is_revoked(jti: str) -> bool:
    raw = (jti or "").strip()
    if not raw:
        return True
    now = time.time()
    _purge_cache(now)
    cached = _CACHE.get(raw)
    if cached is not None:
        return cached > now
    try:
        from db import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                """
                SELECT EXTRACT(EPOCH FROM expires_at) AS exp
                FROM auth_token_revoke
                WHERE jti = %s
                """,
                (raw,),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return False
        exp = float(row["exp"] if isinstance(row, dict) else row[0] or 0)
        if exp > now:
            _CACHE[raw] = exp
            return True
        return False
    except Exception:
        return False


def clear_memory_for_tests() -> None:
    """Réservé aux tests."""
    _CACHE.clear()
