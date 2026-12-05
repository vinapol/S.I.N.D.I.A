"""Garde au démarrage : identifiants d'exemple + exposition hors loopback.

Refuse le démarrage si l'API écoute hors loopback sans auth correcte.
Les mots de passe d'infra par défaut (Postgres/Neo4j « sindia ») ne font
qu'émettre un avertissement — volumes/.env existants restent utilisables.
"""

from __future__ import annotations

import os
import sys
from urllib.parse import unquote, urlparse


SAMPLE_BOOTSTRAP_PASSWORD = "change-me-now"
DEFAULT_DB_PASSWORD = "sindia"
DEFAULT_NEO4J_PASSWORD = "sindia"

_LOOPBACK = frozenset({"", "127.0.0.1", "localhost", "::1", "0"})


def _truthy(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _auth_enabled() -> bool:
    return os.getenv("AUTH_ENABLED", "1").strip().lower() not in {
        "",
        "0",
        "false",
        "no",
        "off",
    }


def is_loopback_host(host: str | None) -> bool:
    """True si host est loopback ou absent (défaut local / tests)."""
    h = (host or "").strip().lower()
    if h in _LOOPBACK:
        return True
    # IPv6 loopback avec crochets éventuels
    if h.strip("[]") == "::1":
        return True
    return False


def bind_host_from_env() -> str:
    """Hôte d'écoute annoncé par le Makefile (SINDIA_HOST) ou vide (= loopback)."""
    return (os.getenv("SINDIA_HOST") or os.getenv("BACKEND_HOST") or "").strip()


def _password_from_database_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except Exception:
        return None
    if parsed.password is None:
        return None
    return unquote(parsed.password)


def detect_default_credentials() -> dict[str, bool]:
    """Repère les secrets d'exemple / défauts locaux connus."""
    bootstrap = (os.getenv("AUTH_BOOTSTRAP_PASSWORD") or "").strip()
    neo4j = (os.getenv("NEO4J_PASSWORD") or "").strip()
    postgres_env = (os.getenv("POSTGRES_PASSWORD") or "").strip()
    db_url_pw = _password_from_database_url(os.getenv("DATABASE_URL"))

    postgres_default = False
    if postgres_env == DEFAULT_DB_PASSWORD:
        postgres_default = True
    if db_url_pw == DEFAULT_DB_PASSWORD:
        postgres_default = True
    # DATABASE_URL classique de .env.example sans POSTGRES_PASSWORD explicite
    if not postgres_env and db_url_pw is None and os.getenv("DATABASE_URL"):
        # URL sans mot de passe ≠ défaut ; ne pas alarmer
        pass

    return {
        "bootstrap_sample": bootstrap == SAMPLE_BOOTSTRAP_PASSWORD,
        "postgres_default": postgres_default,
        "neo4j_default": neo4j == DEFAULT_NEO4J_PASSWORD,
    }


def _warn(msg: str) -> None:
    print(f"[sécurité] ATTENTION : {msg}", file=sys.stderr)


def _refuse(msg: str) -> None:
    raise RuntimeError(f"[sécurité] démarrage refusé : {msg}")


def check_startup_security(*, host: str | None = None) -> list[str]:
    """Vérifie auth + secrets ; lève RuntimeError si configuration dangereuse.

    Retourne la liste des avertissements émis (utile pour les tests).
    """
    bind = host if host is not None else bind_host_from_env()
    loopback = is_loopback_host(bind)
    allow_insecure = _truthy("SINDIA_ALLOW_INSECURE")
    auth_on = _auth_enabled()
    flags = detect_default_credentials()
    warnings: list[str] = []

    if not loopback and not auth_on and not allow_insecure:
        _refuse(
            "écoute hors loopback (SINDIA_HOST="
            f"{bind or '?'}) avec AUTH_ENABLED=0. "
            "Activer l'auth (AUTH_ENABLED=1 + mot de passe non trivial), "
            "revenir à 127.0.0.1, ou poser SINDIA_ALLOW_INSECURE=1 "
            "(réseau de confiance uniquement)."
        )

    if auth_on and flags["bootstrap_sample"]:
        if not loopback and not allow_insecure:
            _refuse(
                "AUTH_BOOTSTRAP_PASSWORD vaut encore "
                f"« {SAMPLE_BOOTSTRAP_PASSWORD} » alors que l'API écoute "
                f"sur {bind or '?'}. Changer le mot de passe bootstrap "
                "avant d'exposer le LAN (make backend SINDIA_BIND_LAN=1)."
            )
        msg = (
            "AUTH_BOOTSTRAP_PASSWORD vaut encore "
            f"« {SAMPLE_BOOTSTRAP_PASSWORD} » — à changer immédiatement."
        )
        _warn(msg)
        warnings.append(msg)

    if flags["postgres_default"]:
        msg = (
            "mot de passe Postgres par défaut (« sindia ») détecté — "
            "acceptable en local loopback ; changer POSTGRES_PASSWORD / "
            "DATABASE_URL pour toute exposition réseau."
        )
        _warn(msg)
        warnings.append(msg)

    if flags["neo4j_default"]:
        msg = (
            "mot de passe Neo4j par défaut (« sindia ») détecté — "
            "acceptable en local loopback ; aligner NEO4J_PASSWORD "
            "avant exposition réseau."
        )
        _warn(msg)
        warnings.append(msg)

    if not loopback and allow_insecure:
        msg = (
            "SINDIA_ALLOW_INSECURE=1 : démarrage autorisé hors loopback "
            "malgré une config fragile — réseau de confiance uniquement."
        )
        _warn(msg)
        warnings.append(msg)

    return warnings
