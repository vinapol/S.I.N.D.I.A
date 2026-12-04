"""Handler `GET /world/phys/graph`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_graph_api(user_id: str = DEFAULT_USER_ID):
    """Graphe physique isolé (partition ``{user}__phys``), hors graphe métier."""
    from world.phys_graph import get_phys_graph

    return get_phys_graph(user_id)
