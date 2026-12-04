"""Router domaine `causality`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["causality"])

from api.handlers.causality.causality_journal import causality_journal as _causality_journal
router.add_api_route(
    '/causality',
    _causality_journal,
    methods=['GET'],
    name='causality_journal',
)

from api.handlers.causality.causality_graph import causality_graph as _causality_graph
router.add_api_route(
    '/causality/graph',
    _causality_graph,
    methods=['GET'],
    name='causality_graph',
)

from api.handlers.causality.causality_actions import causality_actions as _causality_actions
router.add_api_route(
    '/causality/actions',
    _causality_actions,
    methods=['GET'],
    name='causality_actions',
)

from api.handlers.causality.causality_candidates import causality_candidates as _causality_candidates
router.add_api_route(
    '/causality/candidates',
    _causality_candidates,
    methods=['GET'],
    name='causality_candidates',
)

from api.handlers.causality.causality_candidate_accept import causality_candidate_accept as _causality_candidate_accept
router.add_api_route(
    '/causality/candidates/{candidate_id}/accept',
    _causality_candidate_accept,
    methods=['POST'],
    name='causality_candidate_accept',
)

from api.handlers.causality.causality_candidate_reject import causality_candidate_reject as _causality_candidate_reject
router.add_api_route(
    '/causality/candidates/{candidate_id}/reject',
    _causality_candidate_reject,
    methods=['POST'],
    name='causality_candidate_reject',
)

from api.handlers.causality.causality_rule_create import causality_rule_create as _causality_rule_create
router.add_api_route(
    '/causality',
    _causality_rule_create,
    methods=['POST'],
    name='causality_rule_create',
)

from api.handlers.causality.causality_manual_catalog import causality_manual_catalog as _causality_manual_catalog
router.add_api_route(
    '/causality/manual',
    _causality_manual_catalog,
    methods=['GET'],
    name='causality_manual_catalog',
)

from api.handlers.causality.causality_manual_seed import causality_manual_seed as _causality_manual_seed
router.add_api_route(
    '/causality/manual/seed',
    _causality_manual_seed,
    methods=['POST'],
    name='causality_manual_seed',
)

from api.handlers.causality.causality_rule_delete import causality_rule_delete as _causality_rule_delete
router.add_api_route(
    '/causality/{regle_id}',
    _causality_rule_delete,
    methods=['DELETE'],
    name='causality_rule_delete',
)

from api.handlers.causality.causality_action_confirm import causality_action_confirm as _causality_action_confirm
router.add_api_route(
    '/causality/actions/{action_id}/confirm',
    _causality_action_confirm,
    methods=['POST'],
    name='causality_action_confirm',
)

from api.handlers.causality.causality_action_reject import causality_action_reject as _causality_action_reject
router.add_api_route(
    '/causality/actions/{action_id}/reject',
    _causality_action_reject,
    methods=['POST'],
    name='causality_action_reject',
)

from api.handlers.causality.causality_approval import causality_approval as _causality_approval
router.add_api_route(
    '/causality/approvals',
    _causality_approval,
    methods=['POST'],
    name='causality_approval',
)

