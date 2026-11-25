"""Authentification SINDIA — login + jeton signé (cookie / Bearer)."""

from auth.config import AUTH_ENABLED, COOKIE_NAME
from auth.users import bootstrap_users, ensure_schema

__all__ = [
    "AUTH_ENABLED",
    "COOKIE_NAME",
    "bootstrap_users",
    "ensure_schema",
]
