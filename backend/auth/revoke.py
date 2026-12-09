"""Révocation de jetons (jti) — Postgres + cache processus + fichier de repli.

Écriture : cache mémoire toujours ; DB si possible ; sinon fichier durable (F14)
pour qu'un logout survienne même pendant une panne Postgres.
Lecture : cache → DB → fichier ; erreur DB → True (fail-closed) sauf si le
fichier confirme explicitement l'absence (pas le cas : fail-closed).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("sindia.auth.revoke")


class RevokeStoreError(RuntimeError):
    """Impossible d'écrire ou de lire la liste de révocation."""


_CACHE: dict[str, float] = {}
_FILE_LOCK = threading.Lock()


def _fallback_path() -> Path:
    explicit = (os.getenv("AUTH_REVOKE_FILE") or "").strip()
    if explicit:
        return Path(explicit).expanduser()
    xdg = (os.getenv("XDG_STATE_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "sindia" / "auth_revoke.json"


def _purge_cache(now: float | None = None) -> None:
    t = now if now is not None else time.time()
    dead = [jti for jti, exp in _CACHE.items() if exp <= t]
    for jti in dead:
        _CACHE.pop(jti, None)


def _load_file() -> dict[str, float]:
    path = _fallback_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    now = time.time()
    out: dict[str, float] = {}
    for k, v in raw.items():
        try:
            exp = float(v)
        except (TypeError, ValueError):
            continue
        if exp > now and isinstance(k, str) and k:
            out[k] = exp
    return out


def _save_file(data: dict[str, float]) -> None:
    path = _fallback_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    tmp.write_text(payload + "\n", encoding="utf-8")
    os.replace(tmp, path)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _write_fallback(jti: str, expires_at: float) -> None:
    with _FILE_LOCK:
        data = _load_file()
        data[jti] = float(expires_at)
        # borne : garde les 5000 plus récents par expiry
        if len(data) > 5000:
            keep = sorted(data.items(), key=lambda kv: kv[1], reverse=True)[:5000]
            data = dict(keep)
        _save_file(data)


def _read_fallback(jti: str) -> float | None:
    with _FILE_LOCK:
        data = _load_file()
    return data.get(jti)


def revoke_jti(jti: str, expires_at: float) -> None:
    """Marque un jti comme révoqué jusqu'à ``expires_at`` (epoch s).

    Toujours écrit en cache mémoire. Si Postgres échoue : fichier de repli
    (F14) puis lève ``RevokeStoreError`` pour signaler la non-persistance DB
    — le logout efface quand même le cookie.
    """
    raw = (jti or "").strip()
    if not raw:
        raise RevokeStoreError("jti manquant")
    exp = float(expires_at)
    _CACHE[raw] = exp
    db_err: Exception | None = None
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
            return
        except Exception as exc:
            conn.rollback()
            db_err = exc
        finally:
            conn.close()
    except Exception as exc:
        db_err = exc

    # Repli durable hors DB (F14)
    try:
        _write_fallback(raw, exp)
    except Exception as file_exc:
        log.warning("revoke fallback file failed: %s", file_exc)
    raise RevokeStoreError(
        f"révocation DB impossible : {db_err} (cache+fichier posés)"
    )


def is_revoked(jti: str) -> bool:
    """True si révoqué. En cas d'erreur DB → True (fail-closed) sauf fichier ok."""
    raw = (jti or "").strip()
    if not raw:
        return True
    now = time.time()
    _purge_cache(now)
    cached = _CACHE.get(raw)
    if cached is not None:
        return cached > now
    fb = _read_fallback(raw)
    if fb is not None and fb > now:
        _CACHE[raw] = fb
        return True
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
        # Multi-workers : sans DB on ne peut pas prouver que le jti est sain.
        return True


def clear_memory_for_tests() -> None:
    """Réservé aux tests."""
    _CACHE.clear()
    path = _fallback_path()
    if path.is_file():
        try:
            path.unlink()
        except OSError:
            pass
