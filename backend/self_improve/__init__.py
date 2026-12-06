"""Auto-amélioration SINDIA — télémétrie, modèle de soi, registre, S4–S7.

Kill switch : ``SELF_IMPROVE_ENABLED=0`` (défaut). Tous les boucles no-op.
"""

from __future__ import annotations

from self_improve.config import (
    SELF_IMPROVE_CRITIC_LLM,
    SELF_IMPROVE_ENABLED,
    SELF_IMPROVE_MAX_CYCLES_PER_DAY,
    SELF_IMPROVE_MAX_IDE_MINUTES,
    SELF_IMPROVE_MAX_LLM_TOKENS,
    SELF_IMPROVE_MAX_WEB_QUERIES,
    is_enabled,
)

__all__ = [
    "SELF_IMPROVE_CRITIC_LLM",
    "SELF_IMPROVE_ENABLED",
    "SELF_IMPROVE_MAX_CYCLES_PER_DAY",
    "SELF_IMPROVE_MAX_IDE_MINUTES",
    "SELF_IMPROVE_MAX_LLM_TOKENS",
    "SELF_IMPROVE_MAX_WEB_QUERIES",
    "is_enabled",
]
