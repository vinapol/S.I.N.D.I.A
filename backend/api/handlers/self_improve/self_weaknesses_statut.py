"""Handler `POST /self/weaknesses/{id}/statut`."""
from __future__ import annotations

from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class SelfWeaknessStatutBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    statut: str = Field(..., min_length=1, max_length=32)


def self_weaknesses_statut(faiblesse_id: str, body: SelfWeaknessStatutBody):
    from self_improve.weaknesses import set_statut

    return set_statut(body.user_id, faiblesse_id, body.statut)
