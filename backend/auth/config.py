"""Config auth (env)."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND / ".env", override=True)

AUTH_ENABLED = os.getenv("AUTH_ENABLED", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "False",
)
COOKIE_NAME = os.getenv("AUTH_COOKIE_NAME", "sindia_session")
COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", "0").strip().lower() in (
    "1",
    "true",
    "True",
)
COOKIE_SAMESITE = os.getenv("AUTH_COOKIE_SAMESITE", "lax").strip().lower() or "lax"
TOKEN_TTL_S = int(os.getenv("AUTH_TOKEN_TTL_S", str(60 * 60 * 24 * 14)))  # 14 j
BOOTSTRAP_USER = (os.getenv("AUTH_BOOTSTRAP_USER") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
BOOTSTRAP_PASSWORD = (os.getenv("AUTH_BOOTSTRAP_PASSWORD") or "").strip()

_SECRET_FILE = Path(
    os.getenv("AUTH_SECRET_FILE", str(_BACKEND / "data" / "auth_secret.txt"))
)


def expose_bearer_token(origin: str | None) -> bool:
    """Le JSON de login ne contient le jeton que si Origin est absent.

    Expo natif n'envoie pas cet en-tête. Un navigateur l'envoie sur tout POST
    (y compris same-origin) et le script de la page ne peut pas le retirer :
    c'est un en-tête interdit. Une XSS qui enveloppe fetch ne reçoit donc
    pas le jeton ; le cookie HttpOnly suffit au desktop.
    """
    return origin is None or origin == ""


def get_secret() -> str:
    """Secret HMAC — env AUTH_SECRET, sinon fichier local auto-généré."""
    env = (os.getenv("AUTH_SECRET") or "").strip()
    if env:
        return env
    _SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if _SECRET_FILE.is_file():
        val = _SECRET_FILE.read_text(encoding="utf-8").strip()
        if val:
            return val
    val = secrets.token_urlsafe(48)
    _SECRET_FILE.write_text(val + "\n", encoding="utf-8")
    try:
        _SECRET_FILE.chmod(0o600)
    except OSError:
        pass
    return val


# Chemins publics (préfixes ou égalité exacte)
# /auth/logout n'est pas public : il modifie l'état (efface le cookie)
# et doit passer par la session + l'en-tête anti-CSRF.
PUBLIC_EXACT = {
    "/auth/login",
    "/auth/status",
    "/health",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/favicon.ico",
}
PUBLIC_PREFIXES = (
    "/docs",
    "/redoc",
)
