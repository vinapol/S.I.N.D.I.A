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
TOKEN_TTL_S = int(os.getenv("AUTH_TOKEN_TTL_S", str(60 * 60 * 24)))  # 24 h (H4)
# Durée de vie absolue depuis le premier login (anti session glissante).
TOKEN_ABSOLUTE_TTL_S = int(
    os.getenv("AUTH_TOKEN_ABSOLUTE_TTL_S", str(60 * 60 * 24 * 7))
)  # 7 j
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


def _write_secret(path: Path, value: str) -> None:
    """Crée le secret directement en 0600 (pas de fenêtre 0644)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, (value + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def expose_bearer_token(origin: str | None) -> bool:
    """Le JSON de login ne contient le jeton que si l'en-tête Origin est absent.

    Expo natif ne l'envoie pas. Une valeur vide (un proxy peut relayer
    ``Origin:``) ne doit pas recevoir le jeton : seul ``None`` compte.
    Un navigateur envoie une origine réelle sur tout POST, et le script
    de la page ne peut pas retirer cet en-tête.
    """
    return origin is None


def get_secret() -> str:
    """Secret HMAC — env AUTH_SECRET, sinon fichier hors du dépôt.

    Un ancien ``backend/data/auth_secret.txt`` est supprimé sans être recopié :
    il a pu être lu tant que l'accès disque n'était pas confiné, donc les
    jetons signés avec sont invalidés.
    """
    env = (os.getenv("AUTH_SECRET") or "").strip()
    if env:
        return env
    path = secret_path()
    legacy = _legacy_secret_file()
    try:
        same = legacy.resolve() == path.resolve()
    except OSError:
        same = False
    if legacy.is_file() and not same:
        try:
            legacy.unlink()
        except OSError:
            pass
    if path.is_file():
        val = path.read_text(encoding="utf-8").strip()
        if val:
            return val
    val = secrets.token_urlsafe(48)
    _write_secret(path, val)
    return val


# Documentation OpenAPI : désactivée hors dev explicite.
ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "0").strip().lower() in (
    "1",
    "true",
    "True",
)

# Chemins publics (préfixes ou égalité exacte)
# /auth/logout n'est pas public : il modifie l'état (efface le cookie)
# et doit passer par la session + l'en-tête anti-CSRF.
PUBLIC_EXACT = {
    "/auth/login",
    "/auth/status",
    "/health",
    "/favicon.ico",
}
PUBLIC_PREFIXES: tuple[str, ...] = ()
if ENABLE_API_DOCS:
    PUBLIC_EXACT |= {"/openapi.json", "/docs", "/redoc"}
    PUBLIC_PREFIXES = ("/docs", "/redoc")
