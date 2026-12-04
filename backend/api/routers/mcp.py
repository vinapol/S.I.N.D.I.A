"""Router domaine `mcp`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["mcp"])

from api.handlers.mcp.mcp_servers_list import mcp_servers_list as _mcp_servers_list
router.add_api_route(
    '/mcp/servers',
    _mcp_servers_list,
    methods=['GET'],
    name='mcp_servers_list',
)

from api.handlers.mcp.mcp_server_create import mcp_server_create as _mcp_server_create
router.add_api_route(
    '/mcp/servers',
    _mcp_server_create,
    methods=['POST'],
    name='mcp_server_create',
)

from api.handlers.mcp.mcp_server_delete import mcp_server_delete as _mcp_server_delete
router.add_api_route(
    '/mcp/servers/{name}',
    _mcp_server_delete,
    methods=['DELETE'],
    name='mcp_server_delete',
)

from api.handlers.mcp.mcp_server_tools import mcp_server_tools as _mcp_server_tools
router.add_api_route(
    '/mcp/servers/{name}/tools',
    _mcp_server_tools,
    methods=['GET'],
    name='mcp_server_tools',
)

from api.handlers.mcp.mcp_server_index import mcp_server_index as _mcp_server_index
router.add_api_route(
    '/mcp/servers/{name}/index',
    _mcp_server_index,
    methods=['POST'],
    name='mcp_server_index',
)

