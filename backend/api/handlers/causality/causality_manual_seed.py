"""Handler `POST /causality/manual/seed`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_manual_seed(body: CausalManualSeed | None = None):
    """Installe (idempotent) les règles causales manuelles."""
    from causality.manual_rules import seed_manual_rules

    body = body or CausalManualSeed()
    return seed_manual_rules(user_id=body.user_id)
