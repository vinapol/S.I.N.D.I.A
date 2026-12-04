"""Handler `POST /world/intents/graph/seed`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_intents_graph_seed(user_id: str = DEFAULT_USER_ID, force: bool = True):
    """Resynchronise INTENTS/ROUTE/TOOLS → graphe de relations."""
    from world.intent_graph import seed_intent_tool_graph

    return seed_intent_tool_graph(user_id, force=force)
