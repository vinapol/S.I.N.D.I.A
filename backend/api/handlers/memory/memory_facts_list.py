"""Handler `GET /memory/facts`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def memory_facts_list(
    user_id: str = DEFAULT_USER_ID,
    include_expired: bool = False,
    conflit: bool | None = None,
    provenance: str | None = None,
    q: str | None = None,
    sort: str = "recent",
):
    return list_facts(
        user_id=user_id,
        include_expired=include_expired,
        conflit=conflit,
        provenance=provenance,
        q=q,
        sort=sort,
    )
