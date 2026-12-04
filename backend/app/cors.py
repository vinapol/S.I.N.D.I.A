"""Origines CORS explicites — pas de regex sur le LAN privé.

Le navigateur n'expose une réponse cross-origin que si l'origine de la
page est listée ici. Le frontend envoie ``credentials: include``
(cookie + Bearer) : l'en-tête ``Access-Control-Allow-Credentials`` est
donc requis pour ces origines, et un joker ``*`` est interdit.

L'app Expo native (fetch React Native) n'envoie pas d'en-tête Origin :
ces requêtes ne sont pas des requêtes CORS et ne dépendent pas de cette
liste. ``CORSMiddleware`` ignore aussi les scopes non HTTP (WebSocket).
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Clients du dépôt. Correspondance exacte (schéma + hôte + port), jamais
# une plage d'adresses.
DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    # Vite — Makefile FRONTEND_PORT=5175 ; 5176 est le repli cité par
    # frontend/vite.config.ts (strictPort évite la dérive, on le garde).
    "http://127.0.0.1:5175",
    "http://localhost:5175",
    "http://127.0.0.1:5176",
    "http://localhost:5176",
    # Tauri 2, binaire desktop / mobile webview :
    #   Linux, macOS, iOS → tauri://localhost
    #   Windows, Android  → http://tauri.localhost
    #   useHttpsScheme    → https://tauri.localhost
    # En dev, la webview charge devUrl (http://127.0.0.1:5175), déjà ci-dessus.
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    # Expo web (Metro, SDK 58) : `expo start` puis « w ». Le fetch natif
    # (téléphone, émulateur) n'a pas d'Origin et n'a pas besoin d'être ici.
    "http://127.0.0.1:8081",
    "http://localhost:8081",
)


def cors_allow_origins() -> list[str]:
    """Défauts du dépôt + origines exactes de ``BACKEND_CORS_ORIGINS``.

    La variable est une liste séparée par des virgules
    (``http://192.168.1.20:8081,http://192.168.1.20:5175``). Chaque entrée
    est une origine, pas un motif. ``*`` est refusé : avec credentials,
    un joker autoriserait n'importe quelle page à lire les réponses.
    """
    extra = [
        part.strip()
        for part in os.getenv("BACKEND_CORS_ORIGINS", "").split(",")
        if part.strip()
    ]
    origins: list[str] = []
    seen: set[str] = set()
    for origin in (*DEFAULT_CORS_ORIGINS, *extra):
        if origin == "*":
            raise ValueError(
                "BACKEND_CORS_ORIGINS refuse « * » : indiquer chaque origine "
                "(schéma://hôte[:port]). Les credentials sont activés."
            )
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
