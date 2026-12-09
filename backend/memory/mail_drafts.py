"""Brouillons mail HITL — jamais d'envoi sans confirmation explicite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_DIR = Path(__file__).resolve().parent.parent / "data" / "mail_drafts"


def _path(user_id: str) -> Path:
    safe = "".join(c for c in (user_id or DEFAULT_USER_ID) if c.isalnum() or c in "-_")[:40]
    return _DIR / f"{safe}.json"


def save_draft(
    user_id: str,
    *,
    to: str,
    subject: str,
    body: str,
    goal: str | None = None,
    project_id: str | None = None,
    quality: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "to": (to or "").strip(),
        "subject": (subject or "").strip(),
        "body": (body or "").strip(),
        "goal": goal,
        "project_id": project_id,
    }
    if quality is not None:
        data["quality"] = quality
    _path(user_id).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"ok": True, "draft": data}


def get_draft(user_id: str) -> dict[str, Any] | None:
    p = _path(user_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_draft(user_id: str) -> None:
    p = _path(user_id)
    if p.exists():
        p.unlink()
