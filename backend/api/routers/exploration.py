"""Router domaine `exploration`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["exploration"])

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

from api.handlers.exploration.exploration_snippets_list_api import exploration_snippets_list_api as _exploration_snippets_list_api
router.add_api_route(
    '/exploration/snippets',
    _exploration_snippets_list_api,
    methods=['GET'],
    name='exploration_snippets_list_api',
)
