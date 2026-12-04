"""Handler `GET /exploration/snippets`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_snippets_list_api(
    user_id: str = DEFAULT_USER_ID,
    sujet: str | None = None,
    verdict: str | None = "passed",
    langage: str | None = None,
    limit: int = 50,
):
    """Liste les snippets persistés (par défaut uniquement les snippets validés)."""
    from exploration.snippet_store import list_snippets
    return list_snippets(
        user_id=user_id, sujet=sujet, verdict=verdict, langage=langage, limit=limit
    )
