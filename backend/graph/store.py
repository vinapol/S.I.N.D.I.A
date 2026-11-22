"""Sélecteur de backend graphe (Phase 5).

L'abstraction core/relations_* reste intacte : seuls les points d'écriture/
lecture persistance consultent ce sélecteur. Le cœur déterministe
(core.infer…) ne connaît jamais Neo4j.
"""

from __future__ import annotations

import os


def backend() -> str:
    """RELATIONS_BACKEND ∈ {postgres, neo4j} — postgres par défaut."""
    return (os.getenv("RELATIONS_BACKEND", "postgres") or "postgres").strip().casefold()


def vers_neo4j() -> bool:
    return backend() == "neo4j"
