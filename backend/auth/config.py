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

def _legacy_secret_file() -> Path:
    return _BACKEND / "data" / "auth_secret.txt"


def secret_path() -> Path:
    """HMAC hors de l'arborescence lisible par les outils fichiers.

    ``AUTH_SECRET_FILE`` si défini, sinon ``$XDG_STATE_HOME/sindia/auth_secret``
    (défaut ``~/.local/state/sindia/auth_secret``).
    """
    explicit = (os.getenv("AUTH_SECRET_FILE") or "").strip()
    if explicit:
        return Path(explicit).expanduser()
    xdg = (os.getenv("XDG_STATE_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "sindia" / "auth_secret"


def _chmod_secret(path: Path) -> None:
    try:
        path.chmod(0o600)
    except OSError:
        pass


def get_secret() -> str:
    """Secret HMAC — env AUTH_SECRET, sinon fichier hors du dépôt."""
    env = (os.getenv("AUTH_SECRET") or "").strip()
    if env:
        return env
    path = secret_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        val = path.read_text(encoding="utf-8").strip()
        if val:
            return val
    legacy = _legacy_secret_file()
    try:
        same = legacy.resolve() == path.resolve()
    except OSError:
        same = False
    if legacy.is_file() and not same:
        val = legacy.read_text(encoding="utf-8").strip()
        if val:
            path.write_text(val + "\n", encoding="utf-8")
            _chmod_secret(path)
            try:
                legacy.unlink()
            except OSError:
                pass
            return val
    val = secrets.token_urlsafe(48)
    path.write_text(val + "\n", encoding="utf-8")
    _chmod_secret(path)
    return val


# Chemins publics (préfixes ou égalité exacte)
PUBLIC_EXACT = {
    "/auth/login",
    "/auth/logout",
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
