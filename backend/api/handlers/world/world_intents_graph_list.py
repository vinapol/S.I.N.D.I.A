"""Handler `GET /world/intents/graph`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def world_intents_graph_list(user_id: str = DEFAULT_USER_ID, limit: int = 300):
    """Catalogue intent → outil stocké dans le graphe (pairs route_vers)."""
    from world.intent_graph import list_intent_routes

    return list_intent_routes(user_id, limit=limit)
