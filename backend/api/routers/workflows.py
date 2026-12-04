"""Router domaine `workflows`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["workflows"])

from api.handlers.workflows.workflows_list import workflows_list as _workflows_list
router.add_api_route(
    '/workflows',
    _workflows_list,
    methods=['GET'],
    name='workflows_list',
)

from api.handlers.workflows.workflows_get import workflows_get as _workflows_get
router.add_api_route(
    '/workflows/{workflow_id}',
    _workflows_get,
    methods=['GET'],
    name='workflows_get',
)

from api.handlers.workflows.workflows_register import workflows_register as _workflows_register
router.add_api_route(
    '/workflows',
    _workflows_register,
    methods=['POST'],
    name='workflows_register',
)

from api.handlers.workflows.workflows_explore import workflows_explore as _workflows_explore
router.add_api_route(
    '/workflows/explore',
    _workflows_explore,
    methods=['POST'],
    name='workflows_explore',
)

from api.handlers.workflows.workflows_run import workflows_run as _workflows_run
router.add_api_route(
    '/workflows/{workflow_id}/run',
    _workflows_run,
    methods=['POST'],
    name='workflows_run',
)

