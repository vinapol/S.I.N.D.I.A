"""Temps propre (Phase 8) — « maintenant » substituable, sans monkeypatch.

Toute la chaîne temporelle (dates FR, narration du recall, backfill RAG,
horloge causale) demande l'heure ici. `SINDIA_NOW` (ISO) la fige — pour les
tests temporels déterministes et pour rejouer un scénario (« il y a 2 h »)
sans jamais toucher à datetime.
"""

from __future__ import annotations

import os
from datetime import datetime


def maintenant() -> datetime:
    """Instant courant, ou l'instant substitué par SINDIA_NOW (ISO)."""
    substitut = os.getenv("SINDIA_NOW", "")
    if substitut:
        try:
            return datetime.fromisoformat(substitut)
        except ValueError:
            pass  # env invalide : on ignore, jamais bloquer
    return datetime.now()
