"""Décisions HITL serveur — jetons one-shot liés user_id + hash proposition.

Le booléen ``approved`` côté client n'est plus accepté. Seul un jeton émis
par le canal humain (``approve_decision``) peut être consommé une fois.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from typing import Any

_LOCK = threading.Lock()
_DECISIONS: dict[str, dict[str, Any]] = {}

DEFAULT_TTL_S = 3600.0


def reset_hitl_decisions_for_tests() -> None:
    with _LOCK:
        _DECISIONS.clear()


def proposal_hash(proposal: dict[str, Any] | None) -> str:
    blob = json.dumps(proposal or {}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def approve_decision(
    user_id: str,
    proposal: dict[str, Any],
    *,
    ttl_s: float = DEFAULT_TTL_S,
    human_channel: bool = True,
) -> dict[str, Any]:
    """Émet un jeton one-shot. Uniquement pour canal humain (UI / HITL).

    Si ``human_channel=False`` (ex. appel outil LLM) → refuse.
    """
    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    if not human_channel:
        return {"ok": False, "error": "human_channel_required"}

    ph = proposal_hash(proposal)
    token = secrets.token_urlsafe(32)
    now = time.time()
    entry = {
        "decision_id": token,
        "user_id": uid,
        "proposal_hash": ph,
        "created_at": now,
        "expires_at": now + max(1.0, float(ttl_s)),
        "consumed": False,
        "status": "approved",
    }
    with _LOCK:
        _DECISIONS[token] = entry
    return {
        "ok": True,
        "decision_id": token,
        "proposal_hash": ph,
        "expires_at": entry["expires_at"],
    }


def consume_decision(
    user_id: str,
    decision_id: str,
    *,
    proposal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Consomme un jeton one-shot. Refuse pending / déjà consommé / TTL / mismatch."""
    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    key = (decision_id or "").strip()
    if not key:
        return {"ok": False, "error": "decision_id_required"}

    now = time.time()
    with _LOCK:
        entry = _DECISIONS.get(key)
        if entry is None:
            return {"ok": False, "error": "unknown_decision"}
        if entry.get("user_id") != uid:
            return {"ok": False, "error": "user_mismatch"}
        if entry.get("consumed"):
            return {"ok": False, "error": "already_consumed"}
        if entry.get("status") == "pending":
            return {"ok": False, "error": "pending_not_executable"}
        if entry.get("status") != "approved":
            return {"ok": False, "error": "not_approved"}
        expires = float(entry.get("expires_at") or 0)
        if now > expires:
            entry["status"] = "expired"
            return {"ok": False, "error": "expired"}
        if proposal is not None:
            ph = proposal_hash(proposal)
            if ph != entry.get("proposal_hash"):
                return {"ok": False, "error": "proposal_mismatch"}
        entry["consumed"] = True
        entry["consumed_at"] = now
        entry["status"] = "consumed"
        return {
            "ok": True,
            "decision_id": key,
            "proposal_hash": entry.get("proposal_hash"),
        }
