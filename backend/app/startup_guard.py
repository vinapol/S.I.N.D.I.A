"""Garde au démarrage : identifiants d'exemple + exposition hors loopback.

Hors loopback : refuse auth off, bootstrap d'exemple, et mots de passe
Postgres / Neo4j / Redis par défaut ou vides (sauf SINDIA_ALLOW_INSECURE=1).
En loopback : avertissements seulement. Volumes/.env existants inchangés.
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
    """Hôte d'écoute / bind annoncé (Compose ou Makefile).

    Évalue aussi ``SINDIA_BIND_ADDR`` (ports Docker) : un bind ``0.0.0.0``
    hors loopback doit refuser les secrets faibles même si ``SINDIA_HOST``
    est vide.
    """
    for key in ("SINDIA_BIND_ADDR", "SINDIA_HOST", "BACKEND_HOST"):
        val = (os.getenv(key) or "").strip()
        if val:
            return val
    return ""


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


def _password_from_redis_url(url: str | None) -> str | None:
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
    db_url = os.getenv("DATABASE_URL")
    db_url_pw = _password_from_database_url(db_url)
    redis_env = (os.getenv("REDIS_PASSWORD") or "").strip()
    redis_url_pw = _password_from_redis_url(os.getenv("REDIS_URL"))

    postgres_default = False
    postgres_empty = False
    db_configured = bool((db_url or "").strip() or postgres_env)
    if db_configured:
        effective_pg = postgres_env or (db_url_pw if db_url_pw is not None else "")
        if effective_pg == DEFAULT_DB_PASSWORD:
            postgres_default = True
        if effective_pg == "":
            postgres_empty = True

    neo4j_configured = bool(
        (os.getenv("NEO4J_URI") or "").strip()
        or (os.getenv("NEO4J_PASSWORD") is not None and "NEO4J_PASSWORD" in os.environ)
        or neo4j
    )
    # Si Neo4j est configuré via URI ou password env : évaluer la faiblesse
    neo4j_default = False
    neo4j_empty = False
    if neo4j_configured or "NEO4J_PASSWORD" in os.environ or "NEO4J_URI" in os.environ:
        if neo4j == DEFAULT_NEO4J_PASSWORD:
            neo4j_default = True
        if neo4j == "":
            neo4j_empty = True
    elif neo4j == DEFAULT_NEO4J_PASSWORD:
        neo4j_default = True

    redis_configured = bool(
        (os.getenv("REDIS_URL") or "").strip()
        or "REDIS_PASSWORD" in os.environ
    )
    redis_empty = False
    if redis_configured or "REDIS_URL" in os.environ or "REDIS_PASSWORD" in os.environ:
        effective_redis = redis_env or (redis_url_pw if redis_url_pw is not None else "")
        # Mot de passe Redis « défaut » = vide (auth off)
        redis_empty = effective_redis == ""

    return {
        "bootstrap_sample": bootstrap == SAMPLE_BOOTSTRAP_PASSWORD,
        "postgres_default": postgres_default,
        "postgres_empty": postgres_empty,
        "neo4j_default": neo4j_default,
        "neo4j_empty": neo4j_empty,
        "redis_empty": redis_empty,
        "postgres_weak": postgres_default or postgres_empty,
        "neo4j_weak": neo4j_default or neo4j_empty,
        "redis_weak": redis_empty,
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

    # Postgres / Neo4j / Redis : refuse hors loopback, avertit en loopback
    infra_issues: list[tuple[str, str]] = []
    if flags["postgres_weak"]:
        why = "par défaut (« sindia »)" if flags["postgres_default"] else "vide"
        infra_issues.append(
            (
                "Postgres",
                f"mot de passe Postgres {why} — changer POSTGRES_PASSWORD / DATABASE_URL",
            )
        )
    if flags["neo4j_weak"]:
        why = "par défaut (« sindia »)" if flags["neo4j_default"] else "vide"
        infra_issues.append(
            (
                "Neo4j",
                f"mot de passe Neo4j {why} — aligner NEO4J_PASSWORD",
            )
        )
    if flags["redis_weak"]:
        infra_issues.append(
            (
                "Redis",
                "mot de passe Redis vide — poser REDIS_PASSWORD (et REDIS_URL)",
            )
        )

    for _label, msg in infra_issues:
        if not loopback and not allow_insecure:
            _refuse(
                f"{msg} alors que l'API écoute sur {bind or '?'}. "
                "Changer le secret, revenir à 127.0.0.1, ou "
                "SINDIA_ALLOW_INSECURE=1 (réseau de confiance uniquement)."
            )
        full = f"{msg} — acceptable en local loopback seulement."
        _warn(full)
        warnings.append(full)

    if not loopback and allow_insecure:
        msg = (
            "SINDIA_ALLOW_INSECURE=1 : démarrage autorisé hors loopback "
            "malgré une config fragile — réseau de confiance uniquement."
        )
        _warn(msg)
        warnings.append(msg)

    return warnings
