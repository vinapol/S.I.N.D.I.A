"""Mémoire par workspace IDE — relue à chaque session, source=user.

Champs : stack, conventions, do_not_touch, et pour un portfolio
les projets et le positionnement. L'écriture mémoire passe par
``create_memory(..., channel='user')`` (le serveur pose source=user).
"""

from __future__ import annotations

import json
from typing import Any

from ide.paths import PathError, read_regular_bytes, workspace_dir, write_regular_bytes

FIELDS = (
    "stack",
    "conventions",
    "do_not_touch",
    "portfolio_projects",
    "positioning",
)

_REL = ".ide/project_notes.json"


def empty_notes() -> dict[str, str]:
    return {k: "" for k in FIELDS}


def read_for_session(slug: str, user_id: str = "") -> dict[str, Any]:
    """Notes du workspace, ou un squelette vide si rien n'a été écrit."""
    try:
        workspace_dir(slug, user_id=user_id or None)
        data, _ = read_regular_bytes(
            slug, _REL, max_bytes=64_000, user_id=user_id or None
        )
    except (PathError, OSError):
        return {"ok": True, "notes": empty_notes(), "present": False}
    try:
        raw = json.loads(data.decode("utf-8"))
    except json.JSONDecodeError:
        return {"ok": True, "notes": empty_notes(), "present": False}
    notes = empty_notes()
    if isinstance(raw, dict):
        for key in FIELDS:
            val = raw.get(key)
            if isinstance(val, str):
                notes[key] = val
    return {"ok": True, "notes": notes, "present": True, "text": format_notes(notes)}


def format_notes(notes: dict[str, str]) -> str:
    lines = ["Notes projet (workspace) :"]
    labels = {
        "stack": "Stack",
        "conventions": "Conventions",
        "do_not_touch": "Ne pas toucher",
        "portfolio_projects": "Projets portfolio",
        "positioning": "Positionnement",
    }
    for key in FIELDS:
        val = (notes.get(key) or "").strip()
        if val:
            lines.append(f"- {labels[key]} : {val}")
    return "\n".join(lines)


def save_notes(slug: str, user_id: str, notes: dict[str, Any]) -> dict[str, Any]:
    """Écrit le fichier workspace et un fait ``source=user``."""
    clean = empty_notes()
    for key in FIELDS:
        val = notes.get(key) if isinstance(notes, dict) else None
        if isinstance(val, str):
            clean[key] = val.strip()
    payload = json.dumps(clean, ensure_ascii=False, indent=2)
    try:
        write_regular_bytes(
            slug,
            _REL,
            payload.encode("utf-8"),
            create_parents=True,
            user_id=user_id,
        )
    except PathError as exc:
        return {"ok": False, "error": str(exc)}

    content = f"[workspace {slug}] {format_notes(clean)}"
    from memory.create_memory import create_memory

    mem = create_memory(
        content,
        tags=["ide", "project_notes", slug],
        user_id=user_id,
        channel="user",
    )
    return {
        "ok": bool(mem.get("ok", True)) and "error" not in mem,
        "notes": clean,
        "memory": mem,
        "channel": "user",
        "source": mem.get("source"),
    }
