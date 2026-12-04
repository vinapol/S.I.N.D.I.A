"""Handler `GET /memory/graph-schema`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_graph_schema():
    """Schéma métier autorisé pour alimenter le graphe (candidates)."""
    from world.graph_feed import schema_info

    return schema_info()
