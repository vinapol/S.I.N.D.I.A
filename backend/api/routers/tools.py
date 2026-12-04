"""Router domaine `tools`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["tools"])

from api.handlers.tools.tools_list import tools_list as _tools_list
router.add_api_route(
    '/tools',
    _tools_list,
    methods=['GET'],
    name='tools_list',
)

from api.handlers.tools.tools_toggle import tools_toggle as _tools_toggle
router.add_api_route(
    '/tools/{name}',
    _tools_toggle,
    methods=['PATCH'],
    name='tools_toggle',
)

from api.handlers.tools.tools_index import tools_index as _tools_index
router.add_api_route(
    '/tools/index',
    _tools_index,
    methods=['GET'],
    name='tools_index',
)

from api.handlers.tools.tools_index_rebuild import tools_index_rebuild as _tools_index_rebuild
router.add_api_route(
    '/tools/index/rebuild',
    _tools_index_rebuild,
    methods=['POST'],
    name='tools_index_rebuild',
)

from api.handlers.tools.tools_run_python import tools_run_python as _tools_run_python
router.add_api_route(
    '/tools/run_python',
    _tools_run_python,
    methods=['POST'],
    name='tools_run_python',
)

