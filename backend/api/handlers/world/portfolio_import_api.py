"""Handler `POST /world/portfolio/import`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def portfolio_import_api(
    user_id: str = DEFAULT_USER_ID,
    limit: int = 100,
    include_forks: bool = False,
):
    """Import GitHub (+ GitLab si token) → thèmes/compétences → seed graphe."""
    from world.portfolio_import import import_and_seed

    return import_and_seed(
        user_id,
        person="moise",
        limit=max(1, min(int(limit or 100), 100)),
        include_forks=include_forks,
    )
