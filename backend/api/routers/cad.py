"""Router domaine `cad`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["cad"])

from api.handlers.cad.cad_backends_http import cad_backends_http as _cad_backends_http
router.add_api_route(
    '/cad/backends',
    _cad_backends_http,
    methods=['GET'],
    name='cad_backends_http',
)

from api.handlers.cad.cad_make_box_http import cad_make_box_http as _cad_make_box_http
router.add_api_route(
    '/cad/make_box',
    _cad_make_box_http,
    methods=['POST'],
    name='cad_make_box_http',
)

from api.handlers.cad.cad_make_bracket_http import cad_make_bracket_http as _cad_make_bracket_http
router.add_api_route(
    '/cad/make_bracket',
    _cad_make_bracket_http,
    methods=['POST'],
    name='cad_make_bracket_http',
)

from api.handlers.cad.cad_list_meshes_http import cad_list_meshes_http as _cad_list_meshes_http
router.add_api_route(
    '/cad/meshes',
    _cad_list_meshes_http,
    methods=['GET'],
    name='cad_list_meshes_http',
)

from api.handlers.cad.cad_delete_mesh_http import cad_delete_mesh_http as _cad_delete_mesh_http
router.add_api_route(
    '/cad/mesh/{mesh_id}',
    _cad_delete_mesh_http,
    methods=['DELETE'],
    name='cad_delete_mesh_http',
)

from api.handlers.cad.cad_mesh_file_http import cad_mesh_file_http as _cad_mesh_file_http
router.add_api_route(
    '/cad/mesh/{mesh_id}/file',
    _cad_mesh_file_http,
    methods=['GET'],
    name='cad_mesh_file_http',
)

from api.handlers.cad.cad_atelier_backends_http import cad_atelier_backends_http as _cad_atelier_backends_http
router.add_api_route(
    '/cad/atelier/backends',
    _cad_atelier_backends_http,
    methods=['GET'],
    name='cad_atelier_backends_http',
)

from api.handlers.cad.cad_atelier_list_http import cad_atelier_list_http as _cad_atelier_list_http
router.add_api_route(
    '/cad/atelier/parts',
    _cad_atelier_list_http,
    methods=['GET'],
    name='cad_atelier_list_http',
)

from api.handlers.cad.cad_atelier_get_http import cad_atelier_get_http as _cad_atelier_get_http
router.add_api_route(
    '/cad/atelier/part/{part_id}',
    _cad_atelier_get_http,
    methods=['GET'],
    name='cad_atelier_get_http',
)

from api.handlers.cad.cad_atelier_new_http import cad_atelier_new_http as _cad_atelier_new_http
router.add_api_route(
    '/cad/atelier/new',
    _cad_atelier_new_http,
    methods=['POST'],
    name='cad_atelier_new_http',
)

from api.handlers.cad.cad_atelier_op_http import cad_atelier_op_http as _cad_atelier_op_http
router.add_api_route(
    '/cad/atelier/op',
    _cad_atelier_op_http,
    methods=['POST'],
    name='cad_atelier_op_http',
)

from api.handlers.cad.cad_atelier_undo_http import cad_atelier_undo_http as _cad_atelier_undo_http
router.add_api_route(
    '/cad/atelier/undo',
    _cad_atelier_undo_http,
    methods=['POST'],
    name='cad_atelier_undo_http',
)

from api.handlers.cad.cad_atelier_consigne_http import cad_atelier_consigne_http as _cad_atelier_consigne_http
router.add_api_route(
    '/cad/atelier/consigne',
    _cad_atelier_consigne_http,
    methods=['POST'],
    name='cad_atelier_consigne_http',
)

from api.handlers.cad.cad_atelier_set_ops_http import cad_atelier_set_ops_http as _cad_atelier_set_ops_http
router.add_api_route(
    '/cad/atelier/set_ops',
    _cad_atelier_set_ops_http,
    methods=['POST'],
    name='cad_atelier_set_ops_http',
)

from api.handlers.cad.cad_atelier_export_step_http import cad_atelier_export_step_http as _cad_atelier_export_step_http
router.add_api_route(
    '/cad/atelier/export_step',
    _cad_atelier_export_step_http,
    methods=['POST'],
    name='cad_atelier_export_step_http',
)

from api.handlers.cad.cad_atelier_step_file_http import cad_atelier_step_file_http as _cad_atelier_step_file_http
router.add_api_route(
    '/cad/atelier/part/{part_id}/step',
    _cad_atelier_step_file_http,
    methods=['GET'],
    name='cad_atelier_step_file_http',
)

