"""Identité runtime SINDIA — aucun profil personnel en dur.

Les données locales restent sous le user_id défini dans `.env`
(`DEFAULT_USER_ID`). Sans env → « default » (démo / clone impersonnel).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)


def _env(name: str, fallback: str) -> str:
    return (os.getenv(name) or fallback).strip() or fallback


# Tenant / partition mémoire-médias (chemins data/.../{user_id}/)
DEFAULT_USER_ID = _env("DEFAULT_USER_ID", "default")

# Vocatif persona (prompt) — local : Moïse ; démo : utilisateur
OWNER_DISPLAY_NAME = _env("OWNER_DISPLAY_NAME", "utilisateur")

# Identité longue optionnelle (persona) — vide = formulation générique
OWNER_FULL_NAME = (os.getenv("OWNER_FULL_NAME") or "").strip()
