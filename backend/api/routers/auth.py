"""Router domaine `auth`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["auth"])

from api.handlers.auth.auth_status import auth_status as _auth_status
router.add_api_route(
    '/auth/status',
    _auth_status,
    methods=['GET'],
    name='auth_status',
)

from api.handlers.auth.auth_login import auth_login as _auth_login
router.add_api_route(
    '/auth/login',
    _auth_login,
    methods=['POST'],
    name='auth_login',
)

from api.handlers.auth.auth_logout import auth_logout as _auth_logout
router.add_api_route(
    '/auth/logout',
    _auth_logout,
    methods=['POST'],
    name='auth_logout',
)

from api.handlers.auth.auth_me import auth_me as _auth_me
router.add_api_route(
    '/auth/me',
    _auth_me,
    methods=['GET'],
    name='auth_me',
)

from api.handlers.auth.auth_change_password import auth_change_password as _auth_change_password
router.add_api_route(
    '/auth/password',
    _auth_change_password,
    methods=['POST'],
    name='auth_change_password',
)

from api.handlers.auth.auth_refresh import auth_refresh as _auth_refresh
router.add_api_route(
    '/auth/refresh',
    _auth_refresh,
    methods=['POST'],
    name='auth_refresh',
)

