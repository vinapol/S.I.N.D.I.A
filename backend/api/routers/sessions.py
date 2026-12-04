"""Router domaine `sessions`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["sessions"])

from api.handlers.sessions.sessions_list import sessions_list as _sessions_list
router.add_api_route(
    '/sessions',
    _sessions_list,
    methods=['GET'],
    name='sessions_list',
)

from api.handlers.sessions.sessions_create import sessions_create as _sessions_create
router.add_api_route(
    '/sessions',
    _sessions_create,
    methods=['POST'],
    name='sessions_create',
)

from api.handlers.sessions.sessions_get import sessions_get as _sessions_get
router.add_api_route(
    '/sessions/{session_id}',
    _sessions_get,
    methods=['GET'],
    name='sessions_get',
)

from api.handlers.sessions.sessions_update import sessions_update as _sessions_update
router.add_api_route(
    '/sessions/{session_id}',
    _sessions_update,
    methods=['PATCH'],
    name='sessions_update',
)

from api.handlers.sessions.sessions_strip_artifact import sessions_strip_artifact as _sessions_strip_artifact
router.add_api_route(
    '/sessions/{session_id}/strip-artifact',
    _sessions_strip_artifact,
    methods=['POST'],
    name='sessions_strip_artifact',
)

from api.handlers.sessions.sessions_patch_artifact import sessions_patch_artifact as _sessions_patch_artifact
router.add_api_route(
    '/sessions/{session_id}/patch-artifact',
    _sessions_patch_artifact,
    methods=['POST'],
    name='sessions_patch_artifact',
)

from api.handlers.sessions.sessions_delete import sessions_delete as _sessions_delete
router.add_api_route(
    '/sessions/{session_id}',
    _sessions_delete,
    methods=['DELETE'],
    name='sessions_delete',
)

