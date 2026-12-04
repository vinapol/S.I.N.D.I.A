"""Router domaine `exploration`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["exploration"])

from api.handlers.exploration.exploration_derive import exploration_derive as _exploration_derive
router.add_api_route(
    '/exploration/challenges/derive',
    _exploration_derive,
    methods=['POST'],
    name='exploration_derive',
)

from api.handlers.exploration.exploration_bench import exploration_bench as _exploration_bench
router.add_api_route(
    '/exploration/bench',
    _exploration_bench,
    methods=['GET'],
    name='exploration_bench',
)

from api.handlers.exploration.exploration_curriculum_seed import exploration_curriculum_seed as _exploration_curriculum_seed
router.add_api_route(
    '/exploration/curriculum/seed',
    _exploration_curriculum_seed,
    methods=['POST'],
    name='exploration_curriculum_seed',
)

from api.handlers.exploration.exploration_get_status import exploration_get_status as _exploration_get_status
router.add_api_route(
    '/exploration',
    _exploration_get_status,
    methods=['GET'],
    name='exploration_get_status',
)

from api.handlers.exploration.exploration_start_api import exploration_start_api as _exploration_start_api
router.add_api_route(
    '/exploration/start',
    _exploration_start_api,
    methods=['POST'],
    name='exploration_start_api',
)

from api.handlers.exploration.exploration_set_sujets import exploration_set_sujets as _exploration_set_sujets
router.add_api_route(
    '/exploration/sujets',
    _exploration_set_sujets,
    methods=['POST'],
    name='exploration_set_sujets',
)

from api.handlers.exploration.exploration_stop_api import exploration_stop_api as _exploration_stop_api
router.add_api_route(
    '/exploration/stop',
    _exploration_stop_api,
    methods=['POST'],
    name='exploration_stop_api',
)

from api.handlers.exploration.exploration_step_api import exploration_step_api as _exploration_step_api
router.add_api_route(
    '/exploration/step',
    _exploration_step_api,
    methods=['POST'],
    name='exploration_step_api',
)

from api.handlers.exploration.exploration_add_links import exploration_add_links as _exploration_add_links
router.add_api_route(
    '/exploration/links',
    _exploration_add_links,
    methods=['POST'],
    name='exploration_add_links',
)

from api.handlers.exploration.exploration_step_web_api import exploration_step_web_api as _exploration_step_web_api
router.add_api_route(
    '/exploration/step-web',
    _exploration_step_web_api,
    methods=['POST'],
    name='exploration_step_web_api',
)

from api.handlers.exploration.exploration_reset_api import exploration_reset_api as _exploration_reset_api
router.add_api_route(
    '/exploration/reset',
    _exploration_reset_api,
    methods=['POST'],
    name='exploration_reset_api',
)

from api.handlers.exploration.exploration_challenges_status_api import exploration_challenges_status_api as _exploration_challenges_status_api
router.add_api_route(
    '/exploration/challenges',
    _exploration_challenges_status_api,
    methods=['GET'],
    name='exploration_challenges_status_api',
)

from api.handlers.exploration.exploration_challenges_start_api import exploration_challenges_start_api as _exploration_challenges_start_api
router.add_api_route(
    '/exploration/challenges/start',
    _exploration_challenges_start_api,
    methods=['POST'],
    name='exploration_challenges_start_api',
)

from api.handlers.exploration.exploration_challenges_stop_api import exploration_challenges_stop_api as _exploration_challenges_stop_api
router.add_api_route(
    '/exploration/challenges/stop',
    _exploration_challenges_stop_api,
    methods=['POST'],
    name='exploration_challenges_stop_api',
)

from api.handlers.exploration.exploration_challenges_reset_api import exploration_challenges_reset_api as _exploration_challenges_reset_api
router.add_api_route(
    '/exploration/challenges/reset',
    _exploration_challenges_reset_api,
    methods=['POST'],
    name='exploration_challenges_reset_api',
)

from api.handlers.exploration.exploration_challenges_step_api import exploration_challenges_step_api as _exploration_challenges_step_api
router.add_api_route(
    '/exploration/challenges/step',
    _exploration_challenges_step_api,
    methods=['POST'],
    name='exploration_challenges_step_api',
)

from api.handlers.exploration.exploration_snippets_list_api import exploration_snippets_list_api as _exploration_snippets_list_api
router.add_api_route(
    '/exploration/snippets',
    _exploration_snippets_list_api,
    methods=['GET'],
    name='exploration_snippets_list_api',
)

from api.handlers.exploration.exploration_compose_status import exploration_compose_status as _exploration_compose_status
router.add_api_route(
    '/exploration/compose',
    _exploration_compose_status,
    methods=['GET'],
    name='exploration_compose_status',
)

from api.handlers.exploration.exploration_compose_recipes import exploration_compose_recipes as _exploration_compose_recipes
router.add_api_route(
    '/exploration/compose/recipes',
    _exploration_compose_recipes,
    methods=['GET'],
    name='exploration_compose_recipes',
)

from api.handlers.exploration.exploration_compose_step import exploration_compose_step as _exploration_compose_step
router.add_api_route(
    '/exploration/compose/step',
    _exploration_compose_step,
    methods=['POST'],
    name='exploration_compose_step',
)

from api.handlers.exploration.exploration_challenges_retry_api import exploration_challenges_retry_api as _exploration_challenges_retry_api
router.add_api_route(
    '/exploration/challenges/retry/{challenge_id}',
    _exploration_challenges_retry_api,
    methods=['POST'],
    name='exploration_challenges_retry_api',
)

