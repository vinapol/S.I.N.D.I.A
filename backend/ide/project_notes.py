"""Mémoire par workspace IDE — relue à chaque session.

Écriture sous ``.ide/`` via ce module uniquement (outils génériques refusés).
Confiance max (channel=user) seulement si ``explicit_user=True``.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ide.paths import (
    PathError,
    read_regular_bytes,
    validate_slug,
    workspace_dir,
    write_regular_bytes,
)

_LOG = logging.getLogger("sindia.ide.project_notes")

FIELDS = (
    "stack",
    "conventions",
    "do_not_touch",
    "portfolio_projects",
    "positioning",
)

_REL = ".ide/project_notes.json"
MAX_NOTES_BYTES = 32_000
MAX_FIELD_LEN = 4_000


def empty_notes() -> dict[str, str]:
    return {k: "" for k in FIELDS}


def read_for_session(slug: str, user_id: str = "") -> dict[str, Any]:
    """Notes du workspace, ou un squelette vide si rien n'a été écrit."""
    try:
        validate_slug(slug)
        workspace_dir(slug, user_id=user_id or None)
        data, size = read_regular_bytes(
            slug, _REL, max_bytes=MAX_NOTES_BYTES + 1, user_id=user_id or None
        )
    except PathError as exc:
        _LOG.warning("project_notes read refused: %s", type(exc).__name__)
        return {"ok": True, "notes": empty_notes(), "present": False}
    except OSError as exc:
        _LOG.warning("project_notes read os error: %s", type(exc).__name__)
        return {"ok": True, "notes": empty_notes(), "present": False}
    if size > MAX_NOTES_BYTES or len(data) > MAX_NOTES_BYTES:
        return {
            "ok": False,
            "error": f"notes trop volumineuses (>{MAX_NOTES_BYTES} octets)",
            "notes": empty_notes(),
            "present": True,
            "refused": True,
        }
    try:
        raw = json.loads(data.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {
            "ok": False,
            "error": "notes illisibles (JSON invalide)",
            "notes": empty_notes(),
            "present": True,
            "refused": True,
        }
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


def save_notes(
    slug: str,
    user_id: str,
    notes: dict[str, Any],
    *,
    explicit_user: bool = False,
) -> dict[str, Any]:
    """Écrit le fichier workspace et un fait mémoire.

    ``explicit_user=True`` (action humaine) → channel=user / confiance haute.
    Sinon → channel=tool / confiance basse (texte agent ou RAG).
    """
    try:
        validate_slug(slug)
    except PathError as exc:
        _LOG.warning("project_notes save slug refused: %s", type(exc).__name__)
        return {"ok": False, "error": "slug_invalide", "refused": True}

    clean = empty_notes()
    for key in FIELDS:
        val = notes.get(key) if isinstance(notes, dict) else None
        if isinstance(val, str):
            text = val.strip()
            if len(text) > MAX_FIELD_LEN:
                return {
                    "ok": False,
                    "error": f"champ {key} trop long (>{MAX_FIELD_LEN})",
                    "refused": True,
                }
            clean[key] = text
    payload = json.dumps(clean, ensure_ascii=False, indent=2)
    raw = payload.encode("utf-8")
    if len(raw) > MAX_NOTES_BYTES:
        return {
            "ok": False,
            "error": f"notes trop volumineuses (>{MAX_NOTES_BYTES} octets)",
            "refused": True,
        }
    try:
        write_regular_bytes(
            slug,
            _REL,
            raw,
            create_parents=True,
            user_id=user_id,
        )
    except PathError as exc:
        _LOG.warning("project_notes write refused: %s", type(exc).__name__)
        return {"ok": False, "error": "write_refused", "refused": True}

    content = f"[workspace {slug}] {format_notes(clean)}"
    from memory.create_memory import create_memory

    if explicit_user:
        channel = "user"
        confiance = 1.0
    else:
        channel = "tool"
        confiance = 0.2

    mem = create_memory(
        content,
        tags=["ide", "project_notes", slug],
        user_id=user_id,
        channel=channel,
        confiance=confiance,
    )
    return {
        "ok": bool(mem.get("ok", True)) and "error" not in mem,
        "notes": clean,
        "memory": mem,
        "channel": channel,
        "source": mem.get("source"),
        "confiance": confiance,
        "explicit_user": explicit_user,
    }
