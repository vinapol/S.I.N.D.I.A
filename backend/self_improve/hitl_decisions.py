"""Décisions HITL serveur — jetons one-shot liés user_id + hash proposition.

Le booléen ``approved`` côté client n'est plus accepté. Seul un jeton émis
par le canal humain (``approve_decision``) peut être consommé une fois.
La décision est liée au hash du patch **et** des chemins exacts.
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


def patch_hash(patch_text: str | None) -> str:
    blob = (patch_text or "").encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def paths_hash(patch_paths: list[str] | None) -> str:
    paths_key = json.dumps(list(patch_paths or []), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(paths_key.encode("utf-8")).hexdigest()


def approve_decision(
    user_id: str,
    proposal: dict[str, Any],
    *,
    human_channel: bool,
    patch_text: str = "",
    patch_paths: list[str] | None = None,
    ttl_s: float = DEFAULT_TTL_S,
) -> dict[str, Any]:
    """Émet un jeton one-shot lié à la proposition **et** au patch exact.

    ``human_channel`` est **obligatoire** (pas de défaut) : seul un canal
    humain authentifié (UI / HITL) peut émettre. Si ``False`` (outil LLM) →
    refuse. Le patch doit être re-présenté à ``consume_decision`` à l'identique.
    """
    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    if not human_channel:
        return {"ok": False, "error": "human_channel_required"}

    ph = proposal_hash(proposal)
    pth = patch_hash(patch_text)
    paths_h = paths_hash(patch_paths)
    token = secrets.token_urlsafe(32)
    now = time.time()
    entry = {
        "decision_id": token,
        "user_id": uid,
        "proposal_hash": ph,
        "patch_hash": pth,
        "paths_hash": paths_h,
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
        "patch_hash": pth,
        "paths_hash": paths_h,
        "expires_at": entry["expires_at"],
    }


def consume_decision(
    user_id: str,
    decision_id: str,
    *,
    proposal: dict[str, Any] | None = None,
    patch_text: str | None = None,
    patch_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Consomme un jeton one-shot. Refuse pending / TTL / mismatch proposition|patch|paths."""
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
        # Patch lié à la décision humaine (obligatoire si la décision en a un)
        expected_patch = entry.get("patch_hash")
        if expected_patch:
            if patch_text is None:
                return {"ok": False, "error": "patch_required"}
            if patch_hash(patch_text) != expected_patch:
                return {"ok": False, "error": "patch_mismatch"}
        expected_paths = entry.get("paths_hash")
        if expected_paths:
            if patch_paths is None:
                return {"ok": False, "error": "paths_required"}
            if paths_hash(patch_paths) != expected_paths:
                return {"ok": False, "error": "paths_mismatch"}
        entry["consumed"] = True
        entry["consumed_at"] = now
        entry["status"] = "consumed"
        return {
            "ok": True,
            "decision_id": key,
            "proposal_hash": entry.get("proposal_hash"),
            "patch_hash": entry.get("patch_hash"),
            "paths_hash": entry.get("paths_hash"),
        }
