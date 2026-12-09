"""Router domaine `world`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["world"])

from api.handlers.world.world_decision_rank import world_decision_rank as _world_decision_rank
router.add_api_route(
    '/world/decision',
    _world_decision_rank,
    methods=['GET'],
    name='world_decision_rank',
)

from api.handlers.world.world_decision_propose import world_decision_propose as _world_decision_propose
router.add_api_route(
    '/world/decision/propose',
    _world_decision_propose,
    methods=['POST'],
    name='world_decision_propose',
)

from api.handlers.world.world_decision_next import world_decision_next as _world_decision_next
router.add_api_route(
    '/world/decision/next',
    _world_decision_next,
    methods=['POST'],
    name='world_decision_next',
)

from api.handlers.world.world_decision_status import world_decision_status as _world_decision_status
router.add_api_route(
    '/world/decision/status',
    _world_decision_status,
    methods=['GET'],
    name='world_decision_status',
)

from api.handlers.world.world_agent_status import world_agent_status as _world_agent_status
router.add_api_route(
    '/world/agent/status',
    _world_agent_status,
    methods=['GET'],
    name='world_agent_status',
)

from api.handlers.world.world_agent_tick import world_agent_tick as _world_agent_tick
router.add_api_route(
    '/world/agent/tick',
    _world_agent_tick,
    methods=['POST'],
    name='world_agent_tick',
)

from api.handlers.world.world_agent_enable import world_agent_enable as _world_agent_enable
router.add_api_route(
    '/world/agent/enable',
    _world_agent_enable,
    methods=['POST'],
    name='world_agent_enable',
)

from api.handlers.world.phys_scenes_api import phys_scenes_api as _phys_scenes_api
router.add_api_route(
    '/world/phys/scenes',
    _phys_scenes_api,
    methods=['GET'],
    name='phys_scenes_api',
)

from api.handlers.world.phys_state_api import phys_state_api as _phys_state_api
router.add_api_route(
    '/world/phys/state',
    _phys_state_api,
    methods=['GET'],
    name='phys_state_api',
)

from api.handlers.world.phys_reset_api import phys_reset_api as _phys_reset_api
router.add_api_route(
    '/world/phys/reset',
    _phys_reset_api,
    methods=['POST'],
    name='phys_reset_api',
)

from api.handlers.world.phys_step_api import phys_step_api as _phys_step_api
router.add_api_route(
    '/world/phys/step',
    _phys_step_api,
    methods=['POST'],
    name='phys_step_api',
)

from api.handlers.world.phys_simulate_api import phys_simulate_api as _phys_simulate_api
router.add_api_route(
    '/world/phys/simulate',
    _phys_simulate_api,
    methods=['POST'],
    name='phys_simulate_api',
)

from api.handlers.world.phys_phone_sample_api import phys_phone_sample_api as _phys_phone_sample_api
router.add_api_route(
    '/world/phys/phone/sample',
    _phys_phone_sample_api,
    methods=['POST'],
    name='phys_phone_sample_api',
)

from api.handlers.world.phys_phone_status_api import phys_phone_status_api as _phys_phone_status_api
router.add_api_route(
    '/world/phys/phone',
    _phys_phone_status_api,
    methods=['GET'],
    name='phys_phone_status_api',
)

from api.handlers.world.phys_predict_api import phys_predict_api as _phys_predict_api
router.add_api_route(
    '/world/phys/predict',
    _phys_predict_api,
    methods=['POST'],
    name='phys_predict_api',
)

from api.handlers.world.phys_calibrate_api import phys_calibrate_api as _phys_calibrate_api
router.add_api_route(
    '/world/phys/calibrate',
    _phys_calibrate_api,
    methods=['POST'],
    name='phys_calibrate_api',
)

from api.handlers.world.phys_status_api import phys_status_api as _phys_status_api
router.add_api_route(
    '/world/phys/status',
    _phys_status_api,
    methods=['GET'],
    name='phys_status_api',
)

from api.handlers.world.phys_graph_api import phys_graph_api as _phys_graph_api
router.add_api_route(
    '/world/phys/graph',
    _phys_graph_api,
    methods=['GET'],
    name='phys_graph_api',
)

from api.handlers.world.portfolio_catalog_api import portfolio_catalog_api as _portfolio_catalog_api
router.add_api_route(
    '/world/portfolio',
    _portfolio_catalog_api,
    methods=['GET'],
    name='portfolio_catalog_api',
)

from api.handlers.world.portfolio_seed_api import portfolio_seed_api as _portfolio_seed_api
router.add_api_route(
    '/world/portfolio/seed',
    _portfolio_seed_api,
    methods=['POST'],
    name='portfolio_seed_api',
)

from api.handlers.world.portfolio_match_api import portfolio_match_api as _portfolio_match_api
router.add_api_route(
    '/world/portfolio/match',
    _portfolio_match_api,
    methods=['POST'],
    name='portfolio_match_api',
)

from api.handlers.world.portfolio_import_api import portfolio_import_api as _portfolio_import_api
router.add_api_route(
    '/world/portfolio/import',
    _portfolio_import_api,
    methods=['POST'],
    name='portfolio_import_api',
)

from api.handlers.world.portfolio_jst6_seed_api import portfolio_jst6_seed_api as _portfolio_jst6_seed_api
router.add_api_route(
    '/world/portfolio/jst6',
    _portfolio_jst6_seed_api,
    methods=['POST'],
    name='portfolio_jst6_seed_api',
)

from api.handlers.world.world_simulate_api import world_simulate_api as _world_simulate_api
router.add_api_route(
    '/world/simulate',
    _world_simulate_api,
    methods=['POST'],
    name='world_simulate_api',
)

from api.handlers.world.world_simulate_digital_api import world_simulate_digital_api as _world_simulate_digital_api
router.add_api_route(
    '/world/simulate/digital',
    _world_simulate_digital_api,
    methods=['POST'],
    name='world_simulate_digital_api',
)

from api.handlers.world.world_predict_api import world_predict_api as _world_predict_api
router.add_api_route(
    '/world/predict',
    _world_predict_api,
    methods=['POST'],
    name='world_predict_api',
)

from api.handlers.world.world_predict_calibrate_api import world_predict_calibrate_api as _world_predict_calibrate_api
router.add_api_route(
    '/world/predict/calibrate',
    _world_predict_calibrate_api,
    methods=['POST'],
    name='world_predict_calibrate_api',
)

from api.handlers.world.world_state_api import world_state_api as _world_state_api
router.add_api_route(
    '/world/state',
    _world_state_api,
    methods=['GET'],
    name='world_state_api',
)

from api.handlers.world.world_state_continuous_api import world_state_continuous_api as _world_state_continuous_api
router.add_api_route(
    '/world/state/continuous',
    _world_state_continuous_api,
    methods=['GET'],
    name='world_state_continuous_api',
)

from api.handlers.world.world_state_snapshots_api import world_state_snapshots_api as _world_state_snapshots_api
router.add_api_route(
    '/world/state/snapshots',
    _world_state_snapshots_api,
    methods=['GET'],
    name='world_state_snapshots_api',
)

from api.handlers.world.world_ops_list import world_ops_list as _world_ops_list
router.add_api_route(
    '/world/ops',
    _world_ops_list,
    methods=['GET'],
    name='world_ops_list',
)

from api.handlers.world.world_ops_propose import world_ops_propose as _world_ops_propose
router.add_api_route(
    '/world/ops',
    _world_ops_propose,
    methods=['POST'],
    name='world_ops_propose',
)

from api.handlers.world.world_ops_accept import world_ops_accept as _world_ops_accept
router.add_api_route(
    '/world/ops/{op_id}/accept',
    _world_ops_accept,
    methods=['POST'],
    name='world_ops_accept',
)

from api.handlers.world.world_ops_reject import world_ops_reject as _world_ops_reject
router.add_api_route(
    '/world/ops/{op_id}/reject',
    _world_ops_reject,
    methods=['POST'],
    name='world_ops_reject',
)

from api.handlers.world.world_intents_graph_list import world_intents_graph_list as _world_intents_graph_list
router.add_api_route(
    '/world/intents/graph',
    _world_intents_graph_list,
    methods=['GET'],
    name='world_intents_graph_list',
)

from api.handlers.world.world_intents_graph_seed import world_intents_graph_seed as _world_intents_graph_seed
router.add_api_route(
    '/world/intents/graph/seed',
    _world_intents_graph_seed,
    methods=['POST'],
    name='world_intents_graph_seed',
)

from api.handlers.world.world_plans_list import world_plans_list as _world_plans_list
router.add_api_route(
    '/world/plans',
    _world_plans_list,
    methods=['GET'],
    name='world_plans_list',
)

from api.handlers.world.world_plans_create import world_plans_create as _world_plans_create
router.add_api_route(
    '/world/plans',
    _world_plans_create,
    methods=['POST'],
    name='world_plans_create',
)

from api.handlers.world.world_plans_get import world_plans_get as _world_plans_get
router.add_api_route(
    '/world/plans/{plan_id}',
    _world_plans_get,
    methods=['GET'],
    name='world_plans_get',
)

from api.handlers.world.world_plans_accept import world_plans_accept as _world_plans_accept
router.add_api_route(
    '/world/plans/{plan_id}/accept',
    _world_plans_accept,
    methods=['POST'],
    name='world_plans_accept',
)

from api.handlers.world.world_plans_reject import world_plans_reject as _world_plans_reject
router.add_api_route(
    '/world/plans/{plan_id}/reject',
    _world_plans_reject,
    methods=['POST'],
    name='world_plans_reject',
)

from api.handlers.world.monde_proposals_api import (
    monde_proposals_accept as _monde_proposals_accept,
    monde_proposals_list as _monde_proposals_list,
    monde_proposals_reject as _monde_proposals_reject,
    monde_proposals_submit as _monde_proposals_submit,
)
from api.handlers.world.monde_models_api import monde_models_list as _monde_models_list
from api.handlers.world.monde_passive_api import monde_passive_summary as _monde_passive_summary
router.add_api_route('/world/monde/proposals', _monde_proposals_list, methods=['GET'], name='monde_proposals_list')
router.add_api_route('/world/monde/proposals', _monde_proposals_submit, methods=['POST'], name='monde_proposals_submit')
router.add_api_route('/world/monde/proposals/{proposal_id}/accept', _monde_proposals_accept, methods=['POST'], name='monde_proposals_accept')
router.add_api_route('/world/monde/proposals/{proposal_id}/reject', _monde_proposals_reject, methods=['POST'], name='monde_proposals_reject')
router.add_api_route('/world/monde/models', _monde_models_list, methods=['GET'], name='monde_models_list')
router.add_api_route('/world/monde/passive', _monde_passive_summary, methods=['GET'], name='monde_passive_summary')

from api.handlers.world.physical_sensors_api import (
    world_physical_facts as _world_physical_facts,
    world_physical_sensors as _world_physical_sensors,
)
router.add_api_route('/world/physical/sensors', _world_physical_sensors, methods=['POST'], name='world_physical_sensors')
router.add_api_route('/world/physical/facts', _world_physical_facts, methods=['GET'], name='world_physical_facts')
