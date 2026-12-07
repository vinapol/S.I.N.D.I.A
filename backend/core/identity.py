"""Identité runtime SINDIA — aucun profil personnel en dur.

Les données locales restent sous le user_id défini dans `.env`
(`DEFAULT_USER_ID`). Sans env → « default » (démo / clone impersonnel).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

# Identifiants acceptés dans prompts / partitions (pas d'injection libre).
USER_ID_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


def _env(name: str, fallback: str) -> str:
    return (os.getenv(name) or fallback).strip() or fallback


# Tenant / partition mémoire-médias (chemins data/.../{user_id}/)
DEFAULT_USER_ID = _env("DEFAULT_USER_ID", "default")

# Vocatif persona (prompt) — local : Moïse ; démo : utilisateur
OWNER_DISPLAY_NAME = _env("OWNER_DISPLAY_NAME", "utilisateur")

# Identité longue optionnelle (persona) — vide = formulation générique
OWNER_FULL_NAME = (os.getenv("OWNER_FULL_NAME") or "").strip()


def is_valid_user_id(user_id: str | None) -> bool:
    return bool(user_id) and bool(USER_ID_RE.fullmatch(str(user_id)))


def sanitize_user_id(user_id: str | None, *, fallback: str | None = None) -> str:
    """Retourne un user_id sûr pour prompts / stockage, sinon ``fallback``."""
    uid = (user_id or "").strip()
    if is_valid_user_id(uid):
        return uid
    fb = fallback if fallback is not None else DEFAULT_USER_ID
    if is_valid_user_id(fb):
        return str(fb)
    return "default"


def prompt_safe_user_id(user_id: str | None) -> str:
    """Identité pour prompts système : jeton lié si présent, sinon validé."""
    try:
        from auth.bind_user import bound_user_id

        bound = bound_user_id()
        if bound and is_valid_user_id(bound):
            return bound
    except Exception:
        pass
    return sanitize_user_id(user_id)
