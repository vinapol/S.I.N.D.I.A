"""Handler `POST /memory/facts/resolve`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_facts_resolve(body: FactResolve):
    """Tranche un conflit : le fait donné gagne, ses rivaux vivants sont rétractés."""
    return resolve_fact(user_id=body.user_id, fact_id=body.fact_id)
