"""Auto-amélioration SINDIA — télémétrie, modèle de soi, registre des faiblesses.

Kill switch : ``SELF_IMPROVE_ENABLED=0`` (défaut). Tous les boucles no-op.
"""

from __future__ import annotations

from self_improve.config import (
    SELF_IMPROVE_CRITIC_LLM,
    SELF_IMPROVE_ENABLED,
    is_enabled,
)

__all__ = [
    "SELF_IMPROVE_CRITIC_LLM",
    "SELF_IMPROVE_ENABLED",
    "is_enabled",
]
