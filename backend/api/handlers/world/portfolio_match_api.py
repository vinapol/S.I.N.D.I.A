"""Handler `POST /world/portfolio/match`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def portfolio_match_api(body: PortfolioMatchBody):
    """Match offre (skills/thèmes) → projets les plus proches."""
    from world.portfolio_graph import match_offer_to_projects

    return match_offer_to_projects(body.skills, body.themes, limit=body.limit)
