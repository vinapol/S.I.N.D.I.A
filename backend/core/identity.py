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

# Aligné sur la création de compte : majuscules, points, @, +, -
# (pas d'espaces, guillemets ni contrôles — anti-injection prompts).
USER_ID_RE = re.compile(r"^[A-Za-z0-9._@+-]{1,64}$")


def _env(name: str, fallback: str) -> str:
    return (os.getenv(name) or fallback).strip() or fallback


# Tenant / partition mémoire-médias (chemins data/.../{user_id}/)
DEFAULT_USER_ID = _env("DEFAULT_USER_ID", "default")

# Vocatif persona (prompt) — local : Moïse ; démo : utilisateur
OWNER_DISPLAY_NAME = _env("OWNER_DISPLAY_NAME", "utilisateur")

# Identité longue optionnelle (persona) — vide = formulation générique
OWNER_FULL_NAME = (os.getenv("OWNER_FULL_NAME") or "").strip()


def _strip_controls(user_id: str) -> str:
    """Retire CR/LF uniquement (identité jeton conservée telle quelle)."""
    return str(user_id).replace("\r", "").replace("\n", "").strip()


def is_valid_user_id(user_id: str | None) -> bool:
    return bool(user_id) and bool(USER_ID_RE.fullmatch(str(user_id)))


class InvalidUserId(ValueError):
    """Identifiant client invalide — à remonter en HTTP 400, jamais en repli propriétaire."""


def sanitize_user_id(user_id: str | None, *, fallback: str | None = None) -> str:
    """Retourne un user_id sûr, sinon ``fallback``.

    Ne pas utiliser pour l'identité authentifiée : préférer
    ``prompt_safe_user_id`` (jeton tel quel, 400 si claim invalide).
    """
    uid = _strip_controls(user_id or "")
    if is_valid_user_id(uid):
        return uid
    fb = fallback if fallback is not None else DEFAULT_USER_ID
    if is_valid_user_id(fb):
        return str(fb)
    return "default"


def prompt_safe_user_id(user_id: str | None) -> str:
    """Identité pour prompts / partition : jeton lié tel quel, sinon claim validé.

    - Jeton présent → identité du jeton (strip CR/LF seulement), **sans** repli.
    - Sinon claim client validé par ``USER_ID_RE``.
    - Claim invalide / vide → ``InvalidUserId`` (HTTP 400), **jamais** le propriétaire.
    """
    try:
        from auth.bind_user import bound_user_id

        bound = bound_user_id()
        if bound:
            cleaned = _strip_controls(bound)
            if cleaned:
                return cleaned
    except Exception:
        pass

    uid = _strip_controls(user_id or "")
    if is_valid_user_id(uid):
        return uid
    raise InvalidUserId("user_id invalide")
