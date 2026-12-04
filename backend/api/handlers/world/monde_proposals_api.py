"""Handlers ``/world/monde/proposals`` (file HITL des actions du monde commun)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from core.identity import DEFAULT_USER_ID


class MondeAtomBody(BaseModel):
    domain: str = "symbolic"
    pred: str
    args: list[str] = Field(default_factory=list)
    value: str | None = None
    cmp: str | None = None
    high: str | None = None


class MondeProposalBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    name: str
    preconditions: list[MondeAtomBody] = Field(default_factory=list)
    add: list[MondeAtomBody] = Field(default_factory=list)
    delete: list[MondeAtomBody] = Field(default_factory=list)
    graph: dict | None = None
    digital: dict | None = None
    physical: list[dict] | None = None


def _graph_from_body(raw: dict | None) -> dict | None:
    if raw is None:
        return None

    def rows(key: str) -> set[tuple]:
        return {tuple(item) for item in (raw.get(key) or [])}

    return {
        "subsets": rows("subsets"),
        "instances": rows("instances"),
        "set_ops": rows("set_ops"),
        "decls": rows("decls"),
        "pairs": rows("pairs"),
        "rules": rows("rules"),
        "negatives": rows("negatives"),
    }


def monde_proposals_list(user_id: str = DEFAULT_USER_ID):
    """Actions imaginées en attente d'un humain."""
    from world.monde_hitl import list_proposals

    return list_proposals(user_id)


def monde_proposals_submit(body: MondeProposalBody):
    """Imagine une action et, si elle est possible, la met en file HITL."""
    from world.monde import Action, assemble
    from world.monde_hitl import atom_from_dict, submit_action

    def atoms(items: list[MondeAtomBody]):
        return tuple(atom_from_dict(a.model_dump()) for a in items)

    action = Action(
        body.name,
        preconditions=atoms(body.preconditions),
        add=atoms(body.add),
        delete=atoms(body.delete),
    )
    if body.graph is None and body.digital is None and body.physical is None:
        from world.monde import assemble_live

        monde = assemble_live(body.user_id)
    else:
        monde = assemble(
            graph=_graph_from_body(body.graph),
            digital=body.digital,
            physical=body.physical,
        )
    return submit_action(body.user_id, action, monde)


def monde_proposals_accept(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    from world.monde_hitl import decide_proposal

    return decide_proposal(user_id, proposal_id, accept=True)


def monde_proposals_reject(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    from world.monde_hitl import decide_proposal

    return decide_proposal(user_id, proposal_id, accept=False)
