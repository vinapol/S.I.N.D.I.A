"""Candidats d'évaluation — validation exporte un fichier, jamais le jeu figé.

Les cas validés vont dans ``data/self_improve/eval_exports/`` pour qu'un
humain les ajoute au manifeste via PR (``verify_manifest_hashes`` intact).
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from self_improve.audit import append_audit
from self_improve.config import UserIdRequired, is_enabled, require_user_id

_LOG = logging.getLogger("sindia.self_improve.eval_candidates")

_LOCK = threading.Lock()
_memory: dict[str, dict[str, Any]] = {}
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def clear_memory() -> None:
    with _LOCK:
        _memory.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _exports_dir() -> Path:
    override = (os.getenv("SELF_IMPROVE_EVAL_EXPORT_DIR") or "").strip()
    if override:
        return Path(override)
    data = (os.getenv("SINDIA_DATA_DIR") or "").strip()
    if data:
        return Path(data) / "self_improve" / "eval_exports"
    return Path(__file__).resolve().parents[1] / "data" / "self_improve" / "eval_exports"


def register_candidate(
    user_id: str,
    *,
    case: dict[str, Any],
    source: str = "manual",
) -> dict[str, Any]:
    """Enregistre un candidat (mémoire process). N'écrit pas dans eval_sets/."""
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}
    cid = str((case or {}).get("id") or uuid.uuid4())
    if not _SAFE_ID.match(cid):
        cid = str(uuid.uuid4())
    row = {
        "id": cid,
        "user_id": uid,
        "statut": "pending",
        "source": source,
        "case": dict(case or {}),
        "created_at": _now().isoformat(),
        "validated_at": None,
        "export_path": None,
    }
    with _LOCK:
        _memory[cid] = row
    return {"ok": True, "candidate": dict(row)}


def list_candidates(
    user_id: str,
    *,
    statut: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "items": [], "error": "user_id_required"}
    lim = max(1, min(200, int(limit)))
    with _LOCK:
        rows = [dict(r) for r in _memory.values() if r.get("user_id") == uid]
    if statut:
        rows = [r for r in rows if r.get("statut") == statut]
    rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return {"ok": True, "items": rows[:lim]}


def validate_candidate(user_id: str, candidate_id: str) -> dict[str, Any]:
    """Marque validé et exporte vers un fichier hors ``eval_sets/``."""
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}
    cid = str(candidate_id).strip()
    if not cid or not _SAFE_ID.match(cid):
        return {"ok": False, "error": "invalid_id"}

    with _LOCK:
        row = _memory.get(cid)
        if not row or row.get("user_id") != uid:
            return {"ok": False, "error": "not_found"}
        if row.get("statut") == "validated":
            return {
                "ok": True,
                "candidate": dict(row),
                "already": True,
                "export_path": row.get("export_path"),
            }

        from self_improve.config import owner_user_id

        owner = owner_user_id()
        is_owner = uid == owner
        # I16 — marque « validé par propriétaire » uniquement si c'est lui.
        if not is_owner:
            return {"ok": False, "error": "owner_only"}
        case = dict(row.get("case") or {})
        case["id"] = cid
        case["validated_by_owner"] = True
        case["validated_by_moise"] = True
        case["validated_at"] = _now().isoformat()
        case["validated_by"] = uid

        export_dir = _exports_dir()
        try:
            export_dir.mkdir(parents=True, exist_ok=True)
            # Refuse writing into the frozen eval_sets tree
            frozen = Path(__file__).resolve().parent / "eval_sets"
            target = (export_dir / f"{cid}.json").resolve()
            if frozen in target.parents or target == frozen:
                return {"ok": False, "error": "frozen_set_forbidden"}
            target.write_text(
                json.dumps(case, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as exc:
            _LOG.warning("eval export failed: %s", type(exc).__name__)
            # Message générique — pas de chemin absolu côté client
            return {"ok": False, "error": "export_failed"}

        rel_export = f"{cid}.json"
        row["statut"] = "validated"
        row["validated_at"] = case["validated_at"]
        row["export_path"] = rel_export
        row["case"] = case
        out = dict(row)
        audit_path = str(target)

    append_audit(
        "result",
        user_id=uid,
        payload={
            "kind": "eval_candidate_validated",
            "candidate_id": cid,
            "export_path": audit_path,
            "mutated_frozen_set": False,
            "validated_by_owner": out["case"].get("validated_by_owner"),
        },
    )
    return {"ok": True, "candidate": out, "export_path": out["export_path"]}
