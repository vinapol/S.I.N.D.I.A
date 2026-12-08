"""Limitation de débit login — Redis si disponible, sinon mémoire processus.

F13 : plafond IP + IP|compte, délai progressif **par compte**, IP réelle via
proxy de confiance, purge périodique du store mémoire.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

log = logging.getLogger("sindia.auth.login")

_LOCK = threading.Lock()
_MEMORY: dict[str, list[float]] = {}
# Échecs récents par compte (pour backoff progressif), indépendants de l'IP.
_ACCOUNT_FAILS: dict[str, list[float]] = {}
_LAST_PURGE = 0.0
_PURGE_EVERY_S = 60.0

# Fenêtre glissante + seuils (surchargeables via env).
_WINDOW_S = max(10, int(os.getenv("AUTH_LOGIN_WINDOW_S", "300") or "300"))
_MAX_IP = max(1, int(os.getenv("AUTH_LOGIN_MAX_PER_IP", "20") or "20"))
_MAX_IP_ACCOUNT = max(
    1, int(os.getenv("AUTH_LOGIN_MAX_PER_ACCOUNT", "10") or "10")
)
# Backoff compte : délai = min(cap, base * 2^(n-1)) après n échecs dans la fenêtre.
_ACCOUNT_BACKOFF_BASE_S = max(
    0.0, float(os.getenv("AUTH_LOGIN_BACKOFF_BASE_S", "1") or "1")
)
_ACCOUNT_BACKOFF_CAP_S = max(
    1.0, float(os.getenv("AUTH_LOGIN_BACKOFF_CAP_S", "60") or "60")
)

# Lua : prune + check + incrément atomiques (IP + composite IP|compte).
_REDIS_CONSUME_LUA = """
local ip_key = KEYS[1]
local combo_key = KEYS[2]
local now = tonumber(ARGV[1])
local cutoff = now - tonumber(ARGV[2])
local max_ip = tonumber(ARGV[3])
local max_combo = tonumber(ARGV[4])
local member = ARGV[5]
local ttl = tonumber(ARGV[6])

redis.call('ZREMRANGEBYSCORE', ip_key, 0, cutoff)
redis.call('ZREMRANGEBYSCORE', combo_key, 0, cutoff)

local ip_n = redis.call('ZCARD', ip_key)
if ip_n >= max_ip then
  return 'ip'
end
local combo_n = redis.call('ZCARD', combo_key)
if combo_n >= max_combo then
  return 'ipacc'
end

redis.call('ZADD', ip_key, now, member)
redis.call('ZADD', combo_key, now, member)
redis.call('EXPIRE', ip_key, ttl)
redis.call('EXPIRE', combo_key, ttl)
return 'ok'
"""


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


def _combo_value(ip: str, account: str) -> str:
    return f"{(ip or '').strip().lower() or 'unknown'}|{(account or '').strip().lower() or 'unknown'}"


def _prune(timestamps: list[float], now: float) -> list[float]:
    cutoff = now - _WINDOW_S
    return [t for t in timestamps if t >= cutoff]


def _maybe_purge(now: float) -> None:
    """Purge périodique des clés mémoire expirées (F13)."""
    global _LAST_PURGE
    if now - _LAST_PURGE < _PURGE_EVERY_S:
        return
    _LAST_PURGE = now
    dead_mem = [k for k, stamps in _MEMORY.items() if not _prune(stamps, now)]
    for k in dead_mem:
        _MEMORY.pop(k, None)
    dead_acc = [
        k for k, stamps in _ACCOUNT_FAILS.items() if not _prune(stamps, now)
    ]
    for k in dead_acc:
        _ACCOUNT_FAILS.pop(k, None)


def clear_memory_for_tests() -> None:
    with _LOCK:
        _MEMORY.clear()
        _ACCOUNT_FAILS.clear()
        global _LAST_PURGE
        _LAST_PURGE = 0.0


def account_backoff_seconds(account: str, *, now: float | None = None) -> float:
    """Délai progressif par compte (indépendant de l'IP)."""
    acc = (account or "").strip().lower() or "unknown"
    t = now if now is not None else time.time()
    with _LOCK:
        stamps = _prune(_ACCOUNT_FAILS.get(acc, []), t)
        _ACCOUNT_FAILS[acc] = stamps
        n = len(stamps)
    if n <= 0 or _ACCOUNT_BACKOFF_BASE_S <= 0:
        return 0.0
    delay = _ACCOUNT_BACKOFF_BASE_S * (2 ** max(0, n - 1))
    return min(_ACCOUNT_BACKOFF_CAP_S, delay)


def record_account_failure(account: str) -> None:
    """Enregistre un échec auth pour le backoff compte."""
    acc = (account or "").strip().lower() or "unknown"
    now = time.time()
    with _LOCK:
        _maybe_purge(now)
        stamps = _prune(_ACCOUNT_FAILS.get(acc, []), now)
        stamps.append(now)
        _ACCOUNT_FAILS[acc] = stamps


def clear_account_failures(account: str) -> None:
    acc = (account or "").strip().lower() or "unknown"
    with _LOCK:
        _ACCOUNT_FAILS.pop(acc, None)


def _memory_consume(ip_key: str, combo_key: str, now: float) -> tuple[bool, str | None]:
    with _LOCK:
        _maybe_purge(now)
        ip_stamps = _prune(_MEMORY.get(ip_key, []), now)
        combo_stamps = _prune(_MEMORY.get(combo_key, []), now)
        if len(ip_stamps) >= _MAX_IP:
            _MEMORY[ip_key] = ip_stamps
            _MEMORY[combo_key] = combo_stamps
            return False, "ip"
        if len(combo_stamps) >= _MAX_IP_ACCOUNT:
            _MEMORY[ip_key] = ip_stamps
            _MEMORY[combo_key] = combo_stamps
            return False, "ipacc"
        ip_stamps.append(now)
        combo_stamps.append(now)
        _MEMORY[ip_key] = ip_stamps
        _MEMORY[combo_key] = combo_stamps
        return True, None


def _memory_clear_combo(combo_key: str) -> None:
    with _LOCK:
        _MEMORY.pop(combo_key, None)


def _redis_consume(
    client: Any, ip_key: str, combo_key: str, now: float
) -> tuple[bool, str | None]:
    member = f"{now:.6f}:{os.getpid()}:{id(object())}"
    ttl = _WINDOW_S + 5
    result = client.eval(
        _REDIS_CONSUME_LUA,
        2,
        ip_key,
        combo_key,
        str(now),
        str(_WINDOW_S),
        str(_MAX_IP),
        str(_MAX_IP_ACCOUNT),
        member,
        str(ttl),
    )
    if isinstance(result, bytes):
        result = result.decode("utf-8", "ignore")
    if result == "ok":
        return True, None
    if result == "ip":
        return False, "ip"
    return False, "ipacc"


def _redis_clear_combo(client: Any, combo_key: str) -> None:
    client.delete(combo_key)


def consume_login_attempt(ip: str, account: str) -> tuple[bool, str | None]:
    """Consomme atomiquement une tentative (IP + IP|compte). (allowed, reason).

    Applique aussi le backoff progressif par compte (F13).
    """
    now = time.time()
    delay = account_backoff_seconds(account, now=now)
    if delay > 0:
        # Dernier échec trop récent → refuse (pas de sleep bloquant le worker).
        acc = (account or "").strip().lower() or "unknown"
        with _LOCK:
            stamps = _ACCOUNT_FAILS.get(acc) or []
            last = stamps[-1] if stamps else 0.0
        if now - last < delay:
            return False, "backoff"

    ip_key = _key("ip", ip)
    combo_key = _key("ipacc", _combo_value(ip, account))
    client = _redis()
    try:
        if client is not None:
            return _redis_consume(client, ip_key, combo_key, now)
    except Exception as exc:
        log.info("login rate-limit redis indisponible (%s) — mémoire", exc)
    return _memory_consume(ip_key, combo_key, now)


def clear_login_failures(ip: str, account: str) -> None:
    """Succès : efface la fenêtre composite IP+compte + backoff compte."""
    combo_key = _key("ipacc", _combo_value(ip, account))
    clear_account_failures(account)
    client = _redis()
    try:
        if client is not None:
            _redis_clear_combo(client, combo_key)
            return
    except Exception as exc:
        log.info("login rate-limit redis clear fail (%s) — mémoire", exc)
    _memory_clear_combo(combo_key)


# Alias de compatibilité (tests / anciens appels) — préfère consume_login_attempt.
def check_login_allowed(ip: str, account: str) -> tuple[bool, str | None]:
    """Lecture seule (non atomique) — déprécié ; utiliser consume_login_attempt."""
    now = time.time()
    if account_backoff_seconds(account, now=now) > 0:
        acc = (account or "").strip().lower() or "unknown"
        with _LOCK:
            stamps = _ACCOUNT_FAILS.get(acc) or []
            last = stamps[-1] if stamps else 0.0
        delay = account_backoff_seconds(account, now=now)
        if now - last < delay:
            return False, "backoff"
    ip_key = _key("ip", ip)
    combo_key = _key("ipacc", _combo_value(ip, account))
    client = _redis()
    try:
        if client is not None:
            pipe = client.pipeline()
            pipe.zremrangebyscore(ip_key, 0, now - _WINDOW_S)
            pipe.zcard(ip_key)
            pipe.zremrangebyscore(combo_key, 0, now - _WINDOW_S)
            pipe.zcard(combo_key)
            _a, ip_n, _b, combo_n = pipe.execute()
            if int(ip_n or 0) >= _MAX_IP:
                return False, "ip"
            if int(combo_n or 0) >= _MAX_IP_ACCOUNT:
                return False, "ipacc"
            return True, None
    except Exception as exc:
        log.info("login rate-limit redis indisponible (%s) — mémoire", exc)

    with _LOCK:
        ip_stamps = _prune(_MEMORY.get(ip_key, []), now)
        combo_stamps = _prune(_MEMORY.get(combo_key, []), now)
        _MEMORY[ip_key] = ip_stamps
        _MEMORY[combo_key] = combo_stamps
        if len(ip_stamps) >= _MAX_IP:
            return False, "ip"
        if len(combo_stamps) >= _MAX_IP_ACCOUNT:
            return False, "ipacc"
        return True, None


def record_login_failure(ip: str, account: str) -> None:
    """Compat : enregistre l'échec compte (backoff)."""
    del ip
    record_account_failure(account)


def record_login_success(ip: str, account: str) -> None:
    clear_login_failures(ip, account)
