"""Journal d'audit append-only + garde-fous de budget (S4–S7).

Chaîne typique : hypothesis → research → experiment → result → hitl_decision.
Stockage fichier ``data/self_improve/audit.jsonl`` (ou mémoire pour tests).

Budget : check+incrément atomiques sous lock ; usage + ``last_cycle_at``
persistés (fichier) pour survivre aux redémarrages.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from self_improve.config import (
    interval_s,
    max_cycles_per_day,
    max_ide_minutes,
    max_llm_tokens,
    max_web_queries,
)

_LOG = logging.getLogger("sindia.self_improve.audit")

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

# F27 — liste blanche payload + rétention.
_AUDIT_PAYLOAD_KEYS = frozenset({
    "kind",
    "module",
    "error_class",
    "queries",
    "queries_used",
    "pages_used",
    "needs_hitl",
    "n_detected",
    "n_proposals",
    "n_stored",
    "candidate_lib",
    "lexicon_gaps",
    "ran",
    "n_gaps",
    "web_queries_used",
    "ok",
    "status",
    "error",
    "forbidden",
    "paths",
    "score",
    "delta",
    "n",
    "count",
    "accepted",
    "proposal_id",
    "cycle_id",
    "faiblesse_id",
    "title",
    "summary",
    "name",
    "version",
    "license",
    "export_path",
    "validated",
})
_AUDIT_MAX_STR = 200
_AUDIT_MAX_LINES = 5000
_GENESIS_HASH = "0" * 64

_LOCK = threading.Lock()
_memory_log: list[dict[str, Any]] = []
_usage: dict[str, dict[str, float]] = {}  # day_iso → counters
_backend = "auto"
_cycle_in_progress = False
_last_cycle_at: float | None = None
_budget_loaded = False
_last_entry_hash: str = _GENESIS_HASH


def set_backend(mode: str) -> None:
    global _backend
    if mode not in ("auto", "memory", "file"):
        raise ValueError(mode)
    _backend = mode


def backend() -> str:
    return _backend


def clear_memory() -> None:
    global _cycle_in_progress, _last_cycle_at, _budget_loaded, _last_entry_hash
    with _LOCK:
        _memory_log.clear()
        _usage.clear()
        _cycle_in_progress = False
        _last_cycle_at = None
        _last_entry_hash = _GENESIS_HASH
        _budget_loaded = True  # éviter un reload fichier après reset tests
        if _backend == "memory":
            return
        # Best-effort : effacer le fichier budget en mode test file/auto
        try:
            path = _budget_path()
            if path.is_file():
                path.unlink()
        except Exception:
            pass


def _sanitize_audit_value(val: Any, *, depth: int = 0) -> Any:
    if depth > 3:
        return None
    if isinstance(val, bool) or val is None:
        return val
    if isinstance(val, (int, float)):
        if isinstance(val, float) and val != val:
            return None
        return val
    if isinstance(val, str):
        cleaned = "".join(ch for ch in val if ch.isprintable() or ch in "\n\t")
        return cleaned[:_AUDIT_MAX_STR]
    if isinstance(val, list):
        out = []
        for item in val[:20]:
            cleaned = _sanitize_audit_value(item, depth=depth + 1)
            if cleaned is not None:
                out.append(cleaned)
        return out
    if isinstance(val, dict):
        return _sanitize_audit_payload(val, depth=depth + 1)
    return None


def _sanitize_audit_payload(
    payload: dict[str, Any] | None,
    *,
    depth: int = 0,
) -> dict[str, Any]:
    """F27 — nettoyage liste blanche (pas de texte brut libre)."""
    if not isinstance(payload, dict) or depth > 3:
        return {}
    out: dict[str, Any] = {}
    for key, val in payload.items():
        k = str(key)
        if k not in _AUDIT_PAYLOAD_KEYS:
            continue
        cleaned = _sanitize_audit_value(val, depth=depth)
        if cleaned is not None:
            out[k] = cleaned
    return out


def _hash_entry(prev_hash: str, body: dict[str, Any]) -> str:
    blob = json.dumps(
        {"prev": prev_hash, "body": body},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _rotate_audit_file_unlocked(path: Path) -> None:
    """Garde les ``_AUDIT_MAX_LINES`` dernières lignes."""
    try:
        if not path.is_file():
            return
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) <= _AUDIT_MAX_LINES:
            return
        kept = lines[-_AUDIT_MAX_LINES:]
        tmp = path.with_suffix(".tmp")
        tmp.write_text("\n".join(kept) + "\n", encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:
        _LOG.warning("audit rotation failed: %s", type(exc).__name__)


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


def _budget_path() -> Path:
    return _data_dir() / "budget.json"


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


def _persist_budget_unlocked() -> None:
    """Écrit usage du jour + last_cycle_at. Appeler sous ``_LOCK``."""
    if _use_memory():
        return
    day = _today()
    payload = {
        "day": day,
        "usage": dict(_ensure_day(day)),
        "last_cycle_at": _last_cycle_at,
    }
    try:
        path = _budget_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)
    except Exception:
        pass


def _load_budget_unlocked() -> None:
    """Charge budget persisté une fois (sauf mode memory). Sous ``_LOCK``."""
    global _budget_loaded, _last_cycle_at
    if _budget_loaded:
        return
    _budget_loaded = True
    if _use_memory():
        return
    try:
        path = _budget_path()
        if not path.is_file():
            return
        raw = json.loads(path.read_text(encoding="utf-8"))
        day = str(raw.get("day") or "")
        usage = raw.get("usage") or {}
        if day == _today() and isinstance(usage, dict):
            row = _ensure_day(day)
            for key in BUDGET_KEYS:
                try:
                    row[key] = float(usage.get(key) or 0.0)
                except (TypeError, ValueError):
                    row[key] = 0.0
        lca = raw.get("last_cycle_at")
        if lca is not None:
            try:
                _last_cycle_at = float(lca)
            except (TypeError, ValueError):
                _last_cycle_at = None
    except Exception:
        pass


def _ensure_day(day: str | None = None) -> dict[str, float]:
    d = day or _today()
    if d not in _usage:
        _usage[d] = {k: 0.0 for k in BUDGET_KEYS}
    return _usage[d]


def current_usage(*, day: str | None = None) -> dict[str, float]:
    with _LOCK:
        _load_budget_unlocked()
        return dict(_ensure_day(day))


def last_cycle_at() -> float | None:
    with _LOCK:
        _load_budget_unlocked()
        return _last_cycle_at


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
        _load_budget_unlocked()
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
    """Vérifie puis incrémente les compteurs **sous le même lock**."""
    limits = budget_limits()
    with _LOCK:
        _load_budget_unlocked()
        usage = dict(_ensure_day())
        proposed = {
            "cycles": usage["cycles"] + float(cycles),
            "web_queries": usage["web_queries"] + float(web_queries),
            "ide_minutes": usage["ide_minutes"] + float(ide_minutes),
            "llm_tokens": usage["llm_tokens"] + float(llm_tokens),
        }
        exceeded = [k for k, lim in limits.items() if proposed[k] > lim]
        if exceeded:
            return {
                "ok": False,
                "error": "budget_exceeded",
                "exceeded": exceeded,
                "usage": usage,
                "limits": limits,
                "proposed": proposed,
            }
        u = _ensure_day()
        u["cycles"] += float(cycles)
        u["web_queries"] += float(web_queries)
        u["ide_minutes"] += float(ide_minutes)
        u["llm_tokens"] += float(llm_tokens)
        usage_out = dict(u)
        _persist_budget_unlocked()
    return {"ok": True, "usage": usage_out, "limits": limits}


def reserve_cycle() -> dict[str, Any]:
    """Réserve 1 cycle (check + incrément + ``cycle_in_progress``) sous un lock.

    Refuse si un cycle est déjà en cours, si l'intervalle depuis
    ``last_cycle_at`` n'est pas écoulé, ou si le budget journalier est saturé.
    """
    global _cycle_in_progress
    limits = budget_limits()
    wait_s = float(interval_s())
    now = time.time()
    with _LOCK:
        _load_budget_unlocked()
        if _cycle_in_progress:
            return {
                "ok": False,
                "error": "cycle_in_progress",
                "usage": dict(_ensure_day()),
                "limits": limits,
            }
        if _last_cycle_at is not None and (now - float(_last_cycle_at)) < wait_s:
            return {
                "ok": False,
                "error": "interval_wait",
                "retry_after_s": max(0.0, wait_s - (now - float(_last_cycle_at))),
                "last_cycle_at": _last_cycle_at,
                "usage": dict(_ensure_day()),
                "limits": limits,
            }
        usage = dict(_ensure_day())
        if usage["cycles"] + 1.0 > limits["cycles"]:
            return {
                "ok": False,
                "error": "budget_exceeded",
                "exceeded": ["cycles"],
                "usage": usage,
                "limits": limits,
            }
        u = _ensure_day()
        u["cycles"] += 1.0
        _cycle_in_progress = True
        _persist_budget_unlocked()
        return {
            "ok": True,
            "usage": dict(u),
            "limits": limits,
            "reserved": True,
        }


def finish_cycle(*, refund: bool = False) -> dict[str, Any]:
    """Libère ``cycle_in_progress`` ; rembourse le cycle si ``refund``."""
    global _cycle_in_progress, _last_cycle_at
    with _LOCK:
        _load_budget_unlocked()
        if refund:
            u = _ensure_day()
            u["cycles"] = max(0.0, float(u.get("cycles") or 0.0) - 1.0)
        else:
            _last_cycle_at = time.time()
        _cycle_in_progress = False
        _persist_budget_unlocked()
        return {
            "ok": True,
            "refunded": bool(refund),
            "usage": dict(_ensure_day()),
            "last_cycle_at": _last_cycle_at,
        }


def append_audit(
    phase: str,
    *,
    user_id: str = "default",
    payload: dict[str, Any] | None = None,
    faiblesse_id: str | None = None,
    cycle_id: str | None = None,
) -> dict[str, Any]:
    """Ajoute une entrée append-only avec chaîne de hash (F27)."""
    global _last_entry_hash
    if phase not in AUDIT_PHASES:
        return {"ok": False, "error": "phase_invalide"}
    body = {
        "ts": _now_iso(),
        "phase": phase,
        "user_id": (user_id or "default").strip() or "default",
        "faiblesse_id": faiblesse_id,
        "cycle_id": cycle_id,
        "payload": _sanitize_audit_payload(payload),
    }

    if _use_memory():
        with _LOCK:
            prev = _last_entry_hash
            entry = {**body, "prev_hash": prev, "hash": _hash_entry(prev, body)}
            _last_entry_hash = entry["hash"]
            _memory_log.append(entry)
        return {"ok": True, "entry": entry, "store": "memory"}

    try:
        path = _audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            prev = _last_entry_hash
            entry = {**body, "prev_hash": prev, "hash": _hash_entry(prev, body)}
            line = json.dumps(entry, ensure_ascii=False, default=str)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            _last_entry_hash = entry["hash"]
            _memory_log.append(entry)
            if len(_memory_log) > _AUDIT_MAX_LINES:
                del _memory_log[: len(_memory_log) - _AUDIT_MAX_LINES]
            _rotate_audit_file_unlocked(path)
        return {"ok": True, "entry": entry, "store": "file"}
    except Exception as exc:
        # F29 — pas de détail d'exception côté client.
        _LOG.warning("audit append fallback memory: %s", type(exc).__name__)
        with _LOCK:
            prev = _last_entry_hash
            entry = {**body, "prev_hash": prev, "hash": _hash_entry(prev, body)}
            _last_entry_hash = entry["hash"]
            _memory_log.append(entry)
        return {
            "ok": True,
            "entry": entry,
            "store": "memory",
            "error": "store_fallback_memory",
        }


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
