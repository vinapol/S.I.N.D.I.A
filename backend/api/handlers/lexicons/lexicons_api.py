"""Handlers API lexiques (L2) — identité jeton uniquement, pas de user_id client."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user
from core.lexicons import LEXICON_NAMES, get_lexicon


class CandidateBody(BaseModel):
    grp: str = Field(..., min_length=1, max_length=64)
    value: str = Field(..., min_length=1, max_length=160)
    op: str = Field(default="add", pattern="^(add|remove)$")
    # Note libre bornée uniquement — le ``trigger`` d'audit est fixé serveur (I7).
    note: str | None = Field(default=None, max_length=200)


class DecideBody(BaseModel):
    accept: bool = True


def _uid(request: Request) -> str:
    return current_user(request)


def lexicons_list(request: Request):
    uid = _uid(request)
    items = []
    for name in sorted(LEXICON_NAMES):
        # Admin / chargement panel : fail-fast si overlay cassée (I9).
        lex = get_lexicon(name, uid, strict_overlay=True)
        items.append(
            {
                "name": name,
                "base_version": lex.base_version,
                "user_version": lex.user_version,
                "groups": {g: list(lex.group_list(g)) for g in sorted(lex.groups)},
            }
        )
    return {"ok": True, "items": items}


def lexicon_get(name: str, request: Request):
    uid = _uid(request)
    if name not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    # Admin / chargement panel : fail-fast si overlay cassée (I9).
    lex = get_lexicon(name, uid, strict_overlay=True)
    return {
        "ok": True,
        "name": name,
        "base_version": lex.base_version,
        "user_version": lex.user_version,
        "groups": {g: list(lex.group_list(g)) for g in sorted(lex.groups)},
        "texts": dict(lex.texts),
    }


def candidates_list(request: Request, lexicon: str | None = None, statut: str = "pending"):
    from core.lexicon_entries import list_entries

    uid = _uid(request)
    rows = list_entries(uid, lexicon=lexicon, statut=statut or None, limit=100)
    return {"ok": True, "items": rows}


def candidate_create(name: str, body: CandidateBody, request: Request):
    from core.lexicon_entries import create_candidate

    uid = _uid(request)
    if name not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    # I7 — provenance d'audit fixée côté serveur (pas de trigger client).
    trig: dict[str, Any] = {
        "kind": "user_message",
        "via": "api",
    }
    note = (body.note or "").strip()
    if note:
        trig["note"] = note[:200]
    return create_candidate(
        uid,
        lexicon=name,
        grp=body.grp,
        value=body.value,
        op=body.op,
        source="user_api",
        trigger=trig,
    )


def candidate_decide(entry_id: str, body: DecideBody, request: Request):
    from core.lexicon_entries import decide

    uid = _uid(request)
    return decide(uid, entry_id, accept=bool(body.accept))


def lexicon_rollback(name: str, request: Request, to_version: int = 0):
    from core.lexicon_entries import rollback

    uid = _uid(request)
    if name not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    return rollback(uid, name, to_version)
