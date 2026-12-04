"""Handler `GET /exploration/compose/recipes`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_compose_recipes(
    user_id: str = DEFAULT_USER_ID,
    statut: str | None = "accepted",
    limit: int = 30,
):
    """Recettes d'assemblage (acceptées = causalité validée)."""
    from exploration import compose_causal

    return compose_causal.list_recipes(user_id=user_id, statut=statut, limit=limit)
