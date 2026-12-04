"""Router domaine `memory`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["memory"])

from api.handlers.memory.memory_ingest import memory_ingest as _memory_ingest
router.add_api_route(
    '/memory/ingest',
    _memory_ingest,
    methods=['POST'],
    name='memory_ingest',
)

from api.handlers.memory.memory_facts_list import memory_facts_list as _memory_facts_list
router.add_api_route(
    '/memory/facts',
    _memory_facts_list,
    methods=['GET'],
    name='memory_facts_list',
)

from api.handlers.memory.memory_facts_create import memory_facts_create as _memory_facts_create
router.add_api_route(
    '/memory/facts',
    _memory_facts_create,
    methods=['POST'],
    name='memory_facts_create',
)

from api.handlers.memory.memory_facts_update import memory_facts_update as _memory_facts_update
router.add_api_route(
    '/memory/facts/{fact_id}',
    _memory_facts_update,
    methods=['PATCH'],
    name='memory_facts_update',
)

from api.handlers.memory.memory_facts_delete import memory_facts_delete as _memory_facts_delete
router.add_api_route(
    '/memory/facts/{fact_id}',
    _memory_facts_delete,
    methods=['DELETE'],
    name='memory_facts_delete',
)

from api.handlers.memory.memory_facts_resolve import memory_facts_resolve as _memory_facts_resolve
router.add_api_route(
    '/memory/facts/resolve',
    _memory_facts_resolve,
    methods=['POST'],
    name='memory_facts_resolve',
)

from api.handlers.memory.memory_candidates_list import memory_candidates_list as _memory_candidates_list
router.add_api_route(
    '/memory/candidates',
    _memory_candidates_list,
    methods=['GET'],
    name='memory_candidates_list',
)

from api.handlers.memory.memory_candidates_accept import memory_candidates_accept as _memory_candidates_accept
router.add_api_route(
    '/memory/candidates/{candidate_id}/accept',
    _memory_candidates_accept,
    methods=['POST'],
    name='memory_candidates_accept',
)

from api.handlers.memory.memory_candidates_reject import memory_candidates_reject as _memory_candidates_reject
router.add_api_route(
    '/memory/candidates/{candidate_id}/reject',
    _memory_candidates_reject,
    methods=['POST'],
    name='memory_candidates_reject',
)

from api.handlers.memory.memory_auto_accept_status import memory_auto_accept_status as _memory_auto_accept_status
router.add_api_route(
    '/memory/auto-accept',
    _memory_auto_accept_status,
    methods=['GET'],
    name='memory_auto_accept_status',
)

from api.handlers.memory.memory_auto_accept_sweep import memory_auto_accept_sweep as _memory_auto_accept_sweep
router.add_api_route(
    '/memory/auto-accept/sweep',
    _memory_auto_accept_sweep,
    methods=['POST'],
    name='memory_auto_accept_sweep',
)

from api.handlers.memory.memory_auto_accept_log import memory_auto_accept_log as _memory_auto_accept_log
router.add_api_route(
    '/memory/auto-accept/log',
    _memory_auto_accept_log,
    methods=['GET'],
    name='memory_auto_accept_log',
)

from api.handlers.memory.consolidation_status_api import consolidation_status_api as _consolidation_status_api
router.add_api_route(
    '/memory/consolidation',
    _consolidation_status_api,
    methods=['GET'],
    name='consolidation_status_api',
)

from api.handlers.memory.consolidation_start_api import consolidation_start_api as _consolidation_start_api
router.add_api_route(
    '/memory/consolidation/start',
    _consolidation_start_api,
    methods=['POST'],
    name='consolidation_start_api',
)

from api.handlers.memory.consolidation_stop_api import consolidation_stop_api as _consolidation_stop_api
router.add_api_route(
    '/memory/consolidation/stop',
    _consolidation_stop_api,
    methods=['POST'],
    name='consolidation_stop_api',
)

from api.handlers.memory.consolidation_step_api import consolidation_step_api as _consolidation_step_api
router.add_api_route(
    '/memory/consolidation/step',
    _consolidation_step_api,
    methods=['POST'],
    name='consolidation_step_api',
)

from api.handlers.memory.consolidation_proposals_list import consolidation_proposals_list as _consolidation_proposals_list
router.add_api_route(
    '/memory/consolidation/proposals',
    _consolidation_proposals_list,
    methods=['GET'],
    name='consolidation_proposals_list',
)

from api.handlers.memory.consolidation_proposal_accept import consolidation_proposal_accept as _consolidation_proposal_accept
router.add_api_route(
    '/memory/consolidation/proposals/{proposal_id}/accept',
    _consolidation_proposal_accept,
    methods=['POST'],
    name='consolidation_proposal_accept',
)

from api.handlers.memory.consolidation_proposal_reject import consolidation_proposal_reject as _consolidation_proposal_reject
router.add_api_route(
    '/memory/consolidation/proposals/{proposal_id}/reject',
    _consolidation_proposal_reject,
    methods=['POST'],
    name='consolidation_proposal_reject',
)

from api.handlers.memory.memory_graph_schema import memory_graph_schema as _memory_graph_schema
router.add_api_route(
    '/memory/graph-schema',
    _memory_graph_schema,
    methods=['GET'],
    name='memory_graph_schema',
)

from api.handlers.memory.memory_purge_preview import memory_purge_preview as _memory_purge_preview
router.add_api_route(
    '/memory/purge/preview',
    _memory_purge_preview,
    methods=['GET'],
    name='memory_purge_preview',
)

from api.handlers.memory.memory_purge_run import memory_purge_run as _memory_purge_run
router.add_api_route(
    '/memory/purge',
    _memory_purge_run,
    methods=['POST'],
    name='memory_purge_run',
)

from api.handlers.memory.memory_relations_list import memory_relations_list as _memory_relations_list
router.add_api_route(
    '/memory/relations',
    _memory_relations_list,
    methods=['GET'],
    name='memory_relations_list',
)

from api.handlers.memory.memory_derived import memory_derived as _memory_derived
router.add_api_route(
    '/memory/derived',
    _memory_derived,
    methods=['GET'],
    name='memory_derived',
)

from api.handlers.memory.memory_subset_create import memory_subset_create as _memory_subset_create
router.add_api_route(
    '/memory/relations/subset',
    _memory_subset_create,
    methods=['POST'],
    name='memory_subset_create',
)

from api.handlers.memory.memory_subset_delete import memory_subset_delete as _memory_subset_delete
router.add_api_route(
    '/memory/relations/subset',
    _memory_subset_delete,
    methods=['DELETE'],
    name='memory_subset_delete',
)

from api.handlers.memory.memory_instance_create import memory_instance_create as _memory_instance_create
router.add_api_route(
    '/memory/relations/instance',
    _memory_instance_create,
    methods=['POST'],
    name='memory_instance_create',
)

from api.handlers.memory.memory_instance_delete import memory_instance_delete as _memory_instance_delete
router.add_api_route(
    '/memory/relations/instance',
    _memory_instance_delete,
    methods=['DELETE'],
    name='memory_instance_delete',
)

from api.handlers.memory.memory_set_op_create import memory_set_op_create as _memory_set_op_create
router.add_api_route(
    '/memory/relations/set_op',
    _memory_set_op_create,
    methods=['POST'],
    name='memory_set_op_create',
)

from api.handlers.memory.memory_set_op_delete import memory_set_op_delete as _memory_set_op_delete
router.add_api_route(
    '/memory/relations/set_op',
    _memory_set_op_delete,
    methods=['DELETE'],
    name='memory_set_op_delete',
)

from api.handlers.memory.memory_decl_create import memory_decl_create as _memory_decl_create
router.add_api_route(
    '/memory/relations/decl',
    _memory_decl_create,
    methods=['POST'],
    name='memory_decl_create',
)

from api.handlers.memory.memory_decl_delete import memory_decl_delete as _memory_decl_delete
router.add_api_route(
    '/memory/relations/decl',
    _memory_decl_delete,
    methods=['DELETE'],
    name='memory_decl_delete',
)

from api.handlers.memory.memory_pair_create import memory_pair_create as _memory_pair_create
router.add_api_route(
    '/memory/relations/pair',
    _memory_pair_create,
    methods=['POST'],
    name='memory_pair_create',
)

from api.handlers.memory.memory_pair_delete import memory_pair_delete as _memory_pair_delete
router.add_api_route(
    '/memory/relations/pair',
    _memory_pair_delete,
    methods=['DELETE'],
    name='memory_pair_delete',
)

from api.handlers.memory.memory_symbol_rename import memory_symbol_rename as _memory_symbol_rename
router.add_api_route(
    '/memory/relations/symbol',
    _memory_symbol_rename,
    methods=['PATCH'],
    name='memory_symbol_rename',
)

