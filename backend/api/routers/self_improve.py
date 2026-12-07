"""Router domaine `self_improve` (S1–S7 + cycle / propositions HITL)."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["self_improve"])

from api.handlers.self_improve.self_weaknesses_list import (
    self_weaknesses_list as _self_weaknesses_list,
)
router.add_api_route(
    "/self/weaknesses",
    _self_weaknesses_list,
    methods=["GET"],
    name="self_weaknesses_list",
)

from api.handlers.self_improve.self_weaknesses_statut import (
    self_weaknesses_statut as _self_weaknesses_statut,
)
router.add_api_route(
    "/self/weaknesses/{faiblesse_id}/statut",
    _self_weaknesses_statut,
    methods=["POST"],
    name="self_weaknesses_statut",
)

from api.handlers.self_improve.self_status import self_status as _self_status
router.add_api_route(
    "/self/status",
    _self_status,
    methods=["GET"],
    name="self_status",
)

from api.handlers.self_improve.self_proposals_list import (
    self_proposals_list as _self_proposals_list,
)
router.add_api_route(
    "/self/proposals",
    _self_proposals_list,
    methods=["GET"],
    name="self_proposals_list",
)

from api.handlers.self_improve.self_proposals_decide import (
    self_proposals_accept as _self_proposals_accept,
    self_proposals_reject as _self_proposals_reject,
)
router.add_api_route(
    "/self/proposals/{proposal_id}/accept",
    _self_proposals_accept,
    methods=["POST"],
    name="self_proposals_accept",
)
router.add_api_route(
    "/self/proposals/{proposal_id}/reject",
    _self_proposals_reject,
    methods=["POST"],
    name="self_proposals_reject",
)

from api.handlers.self_improve.self_audit_list import (
    self_audit_list as _self_audit_list,
)
router.add_api_route(
    "/self/audit",
    _self_audit_list,
    methods=["GET"],
    name="self_audit_list",
)

from api.handlers.self_improve.self_cycle_run import (
    self_cycle_run as _self_cycle_run,
)
router.add_api_route(
    "/self/cycle/run",
    _self_cycle_run,
    methods=["POST"],
    name="self_cycle_run",
)

from api.handlers.self_improve.self_eval_candidates import (
    self_eval_candidates_list as _self_eval_candidates_list,
    self_eval_candidates_validate as _self_eval_candidates_validate,
)
router.add_api_route(
    "/self/eval/candidates",
    _self_eval_candidates_list,
    methods=["GET"],
    name="self_eval_candidates_list",
)
router.add_api_route(
    "/self/eval/candidates/{candidate_id}/validate",
    _self_eval_candidates_validate,
    methods=["POST"],
    name="self_eval_candidates_validate",
)
