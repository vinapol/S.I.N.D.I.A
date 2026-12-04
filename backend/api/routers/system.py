"""Router domaine `system`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["system"])

from api.handlers.system.system_status import system_status as _system_status
router.add_api_route(
    '/system',
    _system_status,
    methods=['GET'],
    name='system_status',
)

