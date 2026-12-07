"""Handlers accept / reject propositions (hash + user jeton, aucun export)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


class SelfProposalDecideBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content_hash: str = Field(..., min_length=64, max_length=64)


def self_proposals_accept(proposal_id: str, body: SelfProposalDecideBody):
    from self_improve.proposals import decide_proposal

    return decide_proposal(
        body.user_id,
        proposal_id,
        accept=True,
        content_hash=body.content_hash,
    )


def self_proposals_reject(proposal_id: str, body: SelfProposalDecideBody):
    from self_improve.proposals import decide_proposal

    return decide_proposal(
        body.user_id,
        proposal_id,
        accept=False,
        content_hash=body.content_hash,
    )
