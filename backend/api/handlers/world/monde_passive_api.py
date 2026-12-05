"""Handler ``GET /world/monde/passive`` — dérives et transitions passives."""

from __future__ import annotations

from core.identity import DEFAULT_USER_ID


def monde_passive_summary(user_id: str = DEFAULT_USER_ID):
    """Résumé des dérives (taux/h, σ, n_eff) et transitions les plus fréquentes."""
    from world.passive_transitions import summary

    return summary(user_id)
