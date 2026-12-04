"""Origines CORS explicites — pas de regex sur le LAN privé.

Le navigateur n'expose une réponse cross-origin que si l'origine de la
page est listée ici. Le frontend envoie ``credentials: include``
(cookie + Bearer) : l'en-tête ``Access-Control-Allow-Credentials`` est
donc requis pour ces origines, et un joker ``*`` ou l'origine ``null``
sont interdits.

L'app Expo native (fetch React Native) n'envoie pas d'en-tête Origin :
ces requêtes ne sont pas des requêtes CORS et ne dépendent pas de cette
liste. ``CORSMiddleware`` ignore aussi les scopes non HTTP (WebSocket).
"""
from __future__ import annotations

import os
import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Desktop uniquement. Vite est figé sur 5175 (Makefile / tauri.conf devUrl).
# Tauri 2, binaire : tauri://localhost (Linux, macOS, iOS),
# http://tauri.localhost (Windows, Android), https://tauri.localhost
# (useHttpsScheme).
DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:5175",
    "http://localhost:5175",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
)

# Hors défaut : port Vite de repli et Expo web. BACKEND_CORS_DEV=1 ou true.
DEV_CORS_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:5176",
    "http://localhost:5176",
    "http://127.0.0.1:8081",
    "http://localhost:8081",
)

_TRUTHY = frozenset({"1", "true", "yes", "on"})

# scheme://host[:port] — minuscules, sans userinfo, chemin, query ni fragment.
# Le port, s'il est présent, est 1–65535 (le chiffre de tête exclut 0).
_ORIGIN_RE = re.compile(
    r"^(?P<scheme>https?|tauri)://"
    r"(?P<host>\[[0-9a-f:.]+\]|[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*)"
    r"(?::(?P<port>[1-9][0-9]{0,4}))?$"
)


def cors_dev_enabled() -> bool:
    """Vrai seulement pour BACKEND_CORS_DEV=1, true, yes ou on."""
    return os.getenv("BACKEND_CORS_DEV", "").strip().lower() in _TRUTHY


def _reject(origin: str, reason: str) -> None:
    raise ValueError(
        f"BACKEND_CORS_ORIGINS : {origin!r} refusé ({reason}). "
        "Forme attendue : scheme://host[:port] avec scheme http, https ou tauri, "
        "port 1–65535. Interdit : « * », « null », joker, userinfo, "
        "slash final, chemin, query, fragment."
    )


def validate_cors_origin(origin: str) -> str:
    """Lève ``ValueError`` si ``origin`` n'est pas une origine exacte."""
    if origin.lower() == "null":
        _reject(origin, "origine « null »")
    if origin == "*" or "*" in origin:
        _reject(origin, "joker")
    if "://" not in origin:
        _reject(origin, "schéma absent")
    if "@" in origin:
        _reject(origin, "userinfo")
    if "?" in origin:
        _reject(origin, "query")
    if "#" in origin:
        _reject(origin, "fragment")
    if origin.endswith("/"):
        _reject(origin, "slash final")
    rest = origin.split("://", 1)[1]
    if "/" in rest:
        _reject(origin, "chemin")
    match = _ORIGIN_RE.fullmatch(origin)
    if match is None:
        _reject(origin, "forme invalide")
    port = match.group("port")
    if port is not None and int(port) > 65535:
        _reject(origin, "port hors plage")
    return origin


def _extra_origins() -> list[str]:
    raw = os.getenv("BACKEND_CORS_ORIGINS", "")
    extras: list[str] = []
    for part in raw.split(","):
        origin = part.strip()
        if not origin:
            continue
        extras.append(validate_cors_origin(origin))
    return extras


def cors_allow_origins() -> list[str]:
    """Défauts desktop, origines de dev si le drapeau est posé, puis l'env.

    ``BACKEND_CORS_ORIGINS`` est une liste d'origines exactes séparées par
    des virgules. Une entrée invalide lève ``ValueError`` : l'API ne démarre
    pas avec une configuration ambiguë.
    """
    configured = list(DEFAULT_CORS_ORIGINS)
    if cors_dev_enabled():
        configured.extend(DEV_CORS_ORIGINS)
    configured.extend(_extra_origins())
    origins: list[str] = []
    seen: set[str] = set()
    for origin in configured:
        if origin in seen:
            continue
        seen.add(origin)
        origins.append(origin)
    return origins


def install_cors(app: FastAPI) -> None:
    """N'accepte, avec credentials, que les origines explicites."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_allow_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
