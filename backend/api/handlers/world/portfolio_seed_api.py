"""Handler `POST /world/portfolio/seed`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def portfolio_seed_api(user_id: str = DEFAULT_USER_ID):
    """Seed projets/thèmes/compétences reliés à moise + ontologie partagée."""
    from world.portfolio_graph import seed_portfolio_graph

    return seed_portfolio_graph(user_id, person="moise")
