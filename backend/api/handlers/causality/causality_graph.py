"""Handler `GET /causality/graph`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_graph(user_id: str = DEFAULT_USER_ID):
    """Causalité symbolique seule (ensembles / applications / équivalences)."""
    from causality.graph_causal import graph_causal_journal

    return graph_causal_journal(user_id)
