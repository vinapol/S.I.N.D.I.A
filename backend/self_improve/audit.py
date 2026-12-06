"""Journal d'audit append-only + garde-fous de budget (S4–S7).

Chaîne typique : hypothesis → research → experiment → result → hitl_decision.
Stockage fichier ``data/self_improve/audit.jsonl`` (ou mémoire pour tests).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from self_improve.config import (
    max_cycles_per_day,
    max_ide_minutes,
    max_llm_tokens,
    max_web_queries,
)

AUDIT_PHASES = (
    "hypothesis",
    "research",
    "experiment",
    "result",
    "hitl_decision",
)

BUDGET_KEYS = (
    "cycles",
    "web_queries",
    "ide_minutes",
    "llm_tokens",
)

_LOCK = threading.Lock()
_memory_log: list[dict[str, Any]] = []
_usage: dict[str, dict[str, float]] = {}  # day_iso → counters
_backend = "auto"


def set_backend(mode: str) -> None:
    global _backend
    if mode not in ("auto", "memory", "file"):
        raise ValueError(mode)
    _backend = mode


def backend() -> str:
    return _backend


def clear_memory() -> None:
    with _LOCK:
        _memory_log.clear()
        _usage.clear()


def _data_dir() -> Path:
    override = (os.getenv("SELF_IMPROVE_AUDIT_DIR") or "").strip()
    if override:
        return Path(override)
    data = (os.getenv("SINDIA_DATA_DIR") or "").strip()
    if data:
        return Path(data) / "self_improve"
    return Path(__file__).resolve().parents[1] / "data" / "self_improve"


def _audit_path() -> Path:
    return _data_dir() / "audit.jsonl"


def _use_memory() -> bool:
    if _backend == "memory":
        return True
    if _backend == "file":
        return False
    return False


def _today() -> str:
    return date.today().isoformat()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_day(day: str | None = None) -> dict[str, float]:
    d = day or _today()
    if d not in _usage:
        _usage[d] = {k: 0.0 for k in BUDGET_KEYS}
    return _usage[d]


def current_usage(*, day: str | None = None) -> dict[str, float]:
    with _LOCK:
        return dict(_ensure_day(day))


def budget_limits() -> dict[str, float]:
    return {
        "cycles": float(max_cycles_per_day()),
        "web_queries": float(max_web_queries()),
        "ide_minutes": float(max_ide_minutes()),
        "llm_tokens": float(max_llm_tokens()),
    }


def check_budget(
    *,
    cycles: float = 0,
    web_queries: float = 0,
    ide_minutes: float = 0,
    llm_tokens: float = 0,
) -> dict[str, Any]:
    """Refuse si l'usage courant + delta dépasse un plafond.

    Retourne ``{"ok": True, ...}`` ou ``{"ok": False, "error": "budget_exceeded", ...}``.
    """
    limits = budget_limits()
    with _LOCK:
        usage = dict(_ensure_day())
    proposed = {
        "cycles": usage["cycles"] + float(cycles),
        "web_queries": usage["web_queries"] + float(web_queries),
        "ide_minutes": usage["ide_minutes"] + float(ide_minutes),
        "llm_tokens": usage["llm_tokens"] + float(llm_tokens),
    }
    exceeded: list[str] = []
    for key, lim in limits.items():
        if proposed[key] > lim:
            exceeded.append(key)
    if exceeded:
        return {
            "ok": False,
            "error": "budget_exceeded",
            "exceeded": exceeded,
            "usage": usage,
            "limits": limits,
            "proposed": proposed,
        }
    return {
        "ok": True,
        "usage": usage,
        "limits": limits,
        "proposed": proposed,
    }


def consume_budget(
    *,
    cycles: float = 0,
    web_queries: float = 0,
    ide_minutes: float = 0,
    llm_tokens: float = 0,
) -> dict[str, Any]:
    """Vérifie puis incrémente les compteurs. Refuse si dépassé."""
    gate = check_budget(
        cycles=cycles,
        web_queries=web_queries,
        ide_minutes=ide_minutes,
        llm_tokens=llm_tokens,
    )
    if not gate.get("ok"):
        return gate
    with _LOCK:
        u = _ensure_day()
        u["cycles"] += float(cycles)
        u["web_queries"] += float(web_queries)
        u["ide_minutes"] += float(ide_minutes)
        u["llm_tokens"] += float(llm_tokens)
        usage = dict(u)
    return {"ok": True, "usage": usage, "limits": budget_limits()}


def append_audit(
    phase: str,
    *,
    user_id: str = "default",
    payload: dict[str, Any] | None = None,
    faiblesse_id: str | None = None,
    cycle_id: str | None = None,
) -> dict[str, Any]:
    """Ajoute une entrée append-only (jamais de rewrite)."""
    if phase not in AUDIT_PHASES:
        return {"ok": False, "error": f"phase invalide: {phase}"}
    entry = {
        "ts": _now_iso(),
        "phase": phase,
        "user_id": (user_id or "default").strip() or "default",
        "faiblesse_id": faiblesse_id,
        "cycle_id": cycle_id,
        "payload": dict(payload or {}),
    }
    line = json.dumps(entry, ensure_ascii=False, default=str)

    if _use_memory():
        with _LOCK:
            _memory_log.append(entry)
        return {"ok": True, "entry": entry, "store": "memory"}

    try:
        path = _audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            _memory_log.append(entry)
        return {"ok": True, "entry": entry, "store": "file", "path": str(path)}
    except Exception as exc:
        with _LOCK:
            _memory_log.append(entry)
        return {"ok": True, "entry": entry, "store": "memory", "fallback": str(exc)}


def list_audit(
    *,
    user_id: str | None = None,
    phase: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    with _LOCK:
        rows = list(_memory_log)
    if user_id:
        uid = user_id.strip() or "default"
        rows = [r for r in rows if r.get("user_id") == uid]
    if phase:
        rows = [r for r in rows if r.get("phase") == phase]
    return rows[-max(1, min(1000, int(limit))) :]
