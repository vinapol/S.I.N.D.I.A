"""Handler `POST /world/portfolio/jst6`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def portfolio_jst6_seed_api(user_id: str = DEFAULT_USER_ID):
    """Seed Jean-Sébastien Techer + projets https://www.jst6.fr/portfolio/."""
    from world.portfolio_jst6 import seed_jean_sebastien

    return seed_jean_sebastien(user_id)
