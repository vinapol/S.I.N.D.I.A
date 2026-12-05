"""Handler ``GET /world/monde/models`` — catalogue + seuils + essais."""

from __future__ import annotations

from core.identity import DEFAULT_USER_ID


def monde_models_list(user_id: str = DEFAULT_USER_ID):
    """Liste les modèles d'action avec valeurs actives / refusées et essais."""
    from world.threshold_learning import models_overview

    return models_overview(user_id)
