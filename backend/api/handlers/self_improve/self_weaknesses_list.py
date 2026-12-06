"""Handler `GET /self/weaknesses`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def self_weaknesses_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str | None = None,
    limit: int = 100,
):
    from self_improve.weaknesses import list_faiblesses

    return list_faiblesses(user_id, statut=statut, limit=limit)
