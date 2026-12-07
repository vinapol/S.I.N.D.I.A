"""Limitation de débit login — Redis si disponible, sinon mémoire processus."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

log = logging.getLogger("sindia.auth.login")

_LOCK = threading.Lock()
_MEMORY: dict[str, list[float]] = {}

# Fenêtre glissante + seuils (surchargeables via env).
_WINDOW_S = max(10, int(os.getenv("AUTH_LOGIN_WINDOW_S", "300") or "300"))
_MAX_IP = max(1, int(os.getenv("AUTH_LOGIN_MAX_PER_IP", "20") or "20"))
_MAX_ACCOUNT = max(1, int(os.getenv("AUTH_LOGIN_MAX_PER_ACCOUNT", "10") or "10"))


def _redis() -> Any | None:
    try:
        from cache.redis_client import get_redis

        client = get_redis()
        client.ping()
        return client
    except Exception:
        return None


def _key(kind: str, value: str) -> str:
    clean = (value or "").strip().lower() or "unknown"
    return f"sindia:login:{kind}:{clean}"


def _prune(timestamps: list[float], now: float) -> list[float]:
    cutoff = now - _WINDOW_S
    return [t for t in timestamps if t >= cutoff]


def _memory_count(key: str, now: float) -> int:
    with _LOCK:
        stamps = _prune(_MEMORY.get(key, []), now)
        _MEMORY[key] = stamps
        return len(stamps)


def _memory_add(key: str, now: float) -> None:
    with _LOCK:
        stamps = _prune(_MEMORY.get(key, []), now)
        stamps.append(now)
        _MEMORY[key] = stamps


def _redis_count(client: Any, key: str, now: float) -> int:
    pipe = client.pipeline()
    pipe.zremrangebyscore(key, 0, now - _WINDOW_S)
    pipe.zcard(key)
    pipe.expire(key, _WINDOW_S + 5)
    _removed, count, _exp = pipe.execute()
    return int(count or 0)


def _redis_add(client: Any, key: str, now: float) -> None:
    member = f"{now:.6f}:{os.getpid()}:{id(object())}"
    pipe = client.pipeline()
    pipe.zadd(key, {member: now})
    pipe.zremrangebyscore(key, 0, now - _WINDOW_S)
    pipe.expire(key, _WINDOW_S + 5)
    pipe.execute()


def clear_memory_for_tests() -> None:
    with _LOCK:
        _MEMORY.clear()


def check_login_allowed(ip: str, account: str) -> tuple[bool, str | None]:
    """True si la tentative peut partir. Sinon (False, raison)."""
    now = time.time()
    ip_key = _key("ip", ip)
    acc_key = _key("acc", account)
    client = _redis()
    try:
        if client is not None:
            if _redis_count(client, ip_key, now) >= _MAX_IP:
                return False, "ip"
            if _redis_count(client, acc_key, now) >= _MAX_ACCOUNT:
                return False, "account"
            return True, None
    except Exception as exc:
        log.info("login rate-limit redis indisponible (%s) — mémoire", exc)

    if _memory_count(ip_key, now) >= _MAX_IP:
        return False, "ip"
    if _memory_count(acc_key, now) >= _MAX_ACCOUNT:
        return False, "account"
    return True, None


def record_login_failure(ip: str, account: str) -> None:
    now = time.time()
    ip_key = _key("ip", ip)
    acc_key = _key("acc", account)
    client = _redis()
    try:
        if client is not None:
            _redis_add(client, ip_key, now)
            _redis_add(client, acc_key, now)
            return
    except Exception as exc:
        log.info("login rate-limit redis write fail (%s) — mémoire", exc)
    _memory_add(ip_key, now)
    _memory_add(acc_key, now)


def record_login_success(ip: str, account: str) -> None:
    """Succès : on ne compte pas comme échec (pas d'incrément)."""
    del ip, account
